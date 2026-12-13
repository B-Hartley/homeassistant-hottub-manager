import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.water_sampling import WaterSampling


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.sampling=WaterSampling()

    def step(self,t,circ,water=37,*,mode="ready",pumps=("Off","Off"),heating=False,seq=None,status="fresh_high_range",age=0,target=28):
        frame=SimpleNamespace(received=t,sequence=t+1 if seq is None else seq,circulation=circ,
            pump1=pumps[0],pump2=pumps[1],heating=heating,native_mode=mode)
        return self.sampling.update(frame,{"spa_status":status,"spa_thermal_source":"packet",
            "spa_target_agreement":"match","spa_physical_water":water,"spa_physical_target":target},t+age)

    def test_idle_at_startup_never_claims_measured_water(self):
        r=self.step(100,False)
        self.assertEqual(r["spa_water_sampling"],"idle_report_unverified")
        self.assertTrue(r["spa_sampling_uncertain"])
        self.assertIsNone(r["spa_last_flow_sample_age"])

    def test_natural_burst_qualifies_then_idle_report_is_uncertain(self):
        self.assertTrue(self.step(100,True)["spa_sampling_uncertain"])
        r=self.step(130,True)
        self.assertEqual(r["spa_water_sampling"],"flow_sample")
        self.assertFalse(r["spa_sampling_uncertain"])
        self.assertEqual(r["spa_last_flow_sample_age"],0)
        r=self.step(160,False)
        self.assertTrue(r["spa_sampling_uncertain"])
        self.assertEqual(r["spa_last_flow_sample_age"],30)

    def test_delayed_changed_post_flow_report_is_plausible(self):
        self.step(100,True,None)
        self.step(130,True,None)
        r=self.step(160,False,37)
        self.assertEqual(r["spa_water_sampling"],"post_flow_report")
        self.assertFalse(r["spa_sampling_uncertain"])
        self.assertTrue(self.step(190,False,37)["spa_sampling_uncertain"])
        self.assertTrue(self.step(220,False,37.5)["spa_sampling_uncertain"])

    def test_duplicates_cannot_advance_settling(self):
        first=self.step(100,True)
        again=self.step(100,True,age=5)
        self.assertEqual(first["spa_water_sampling"],again["spa_water_sampling"])
        self.assertTrue(again["spa_sampling_uncertain"])
        self.assertEqual(self.step(130,True)["spa_water_sampling"],"flow_sample")
        r=self.step(130,False)
        self.assertTrue(r["spa_sampling_uncertain"])
        self.assertEqual(r["spa_water_sampling"],"inconsistent_packet")

    def test_stale_missing_or_mode_change_breaks_continuity(self):
        self.step(100,True)
        self.step(130,True)
        r=self.step(160,False,status="stale_packet")
        self.assertIsNone(r["spa_last_flow_sample_age"])
        self.assertTrue(self.step(190,False)["spa_sampling_uncertain"])
        self.step(220,True)
        self.step(250,True)
        self.assertTrue(self.step(280,True,mode="rest")["spa_sampling_uncertain"])

    def test_long_gap_does_not_qualify_flow(self):
        self.step(100,True)
        r=self.step(220,True)
        self.assertEqual(r["spa_water_sampling"],"flow_settling")
        self.assertTrue(r["spa_sampling_uncertain"])

    def test_pump_flow_is_distinct_from_heater_status(self):
        self.step(100,False,pumps=("Low","Off"),heating=True)
        self.assertEqual(self.step(130,False,pumps=("Low","Off"),heating=True)["spa_water_sampling"],"flow_sample")
        self.assertTrue(self.step(160,False,heating=True)["spa_sampling_uncertain"])

    def test_old_fork_does_not_invent_circulation(self):
        r=self.step(100,None)
        self.assertEqual(r["spa_water_sampling"],"circulation_not_reported")
        self.assertIsNone(r["spa_last_flow_sample_age"])
        self.assertFalse(r["spa_sampling_uncertain"])

    def test_only_one_delayed_numeric_report_per_settled_cycle(self):
        self.step(100,True,None)
        self.step(125,True,None)
        self.step(130,False,None)
        self.assertEqual(self.step(145,False,37)["spa_water_sampling"],"post_flow_report")
        r=self.step(150,False,37.5)
        self.assertEqual(r["spa_water_sampling"],"idle_report_unverified")
        self.assertEqual(r["spa_last_flow_sample_age"],5)
        self.step(155,True,None)
        self.step(180,True,None)
        self.assertEqual(self.step(185,False,37.5)["spa_water_sampling"],"post_flow_report")

    def test_unsettled_new_burst_cannot_borrow_prior_flow_qualification(self):
        self.step(100,True,37)
        self.step(125,True,37)
        self.step(130,False,None)
        self.step(135,True,None)
        r=self.step(140,False,36.5)
        self.assertEqual(r["spa_water_sampling"],"idle_report_unverified")
        self.assertTrue(r["spa_sampling_uncertain"])

    def test_target_change_cannot_reuse_prior_cycle(self):
        self.step(100,True,None)
        self.step(125,True,None)
        self.step(130,False,None)
        r=self.step(135,False,37,target=28.5)
        self.assertEqual(r["spa_water_sampling"],"idle_report_unverified")
        self.assertTrue(r["spa_sampling_uncertain"])

    def test_unverified_off_state_invalidates_post_flow_proof(self):
        self.step(100,True,None)
        self.step(125,True,None)
        self.step(130,False,None,pumps=(None,"Off"))
        self.assertEqual(self.step(135,False,37)["spa_water_sampling"],"idle_report_unverified")
