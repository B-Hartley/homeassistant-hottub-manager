import unittest
from types import SimpleNamespace
from math import exp
from custom_components.hottub_manager.cooling_estimate import CoolingEstimate

class CoolingEstimateTests(unittest.TestCase):
    def setUp(self):
        self.e=CoolingEstimate()
        self.physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
            "spa_thermal_source":"packet","spa_native_mode":"ready","spa_physical_target":28,
            "spa_physical_pump1":"Off","spa_physical_pump2":"Off","spa_physical_heating":False,
            "spa_physical_water":37}
        self.signals=SimpleNamespace(lid="closed",people=False,jets=False,circulation=None)
        self.model={"loss":.0105,"cooling_count":11}
        self.ambient=10

    def step(self,t,circ,water=37,**changes):
        frame=SimpleNamespace(received=t,sequence=t+1,circulation=circ)
        return self.e.update(t,frame,self.physical|{"spa_physical_water":water}|changes,
                             self.signals,self.ambient,self.model)

    def anchor(self):
        self.assertEqual(self.step(100,True)["cooling_estimate_status"],"waiting_for_circulation_sample")
        self.assertEqual(self.step(130,True)["cooling_estimate_status"],"circulation_sample")

    def test_cooling_and_held_packet_does_not_renew_anchor(self):
        self.anchor()
        for t in range(160,3731,30):
            result=self.step(t,False,None if t>1900 else 37)
        self.assertEqual(result["estimated_water_age"],3600)
        self.assertAlmostEqual(result["estimated_water"],10+27*exp(-.0105),places=2)
        self.assertLess(result["estimated_water_low"],result["estimated_water"])
        self.assertGreater(result["estimated_water_high"],result["estimated_water"])
        self.assertEqual(result["cooling_estimate_source"],"packet_circulation")

    def test_expiry_and_no_anchor_from_cached_numeric_packet(self):
        self.anchor()
        for t in range(160,9191,30):
            result=self.step(t,False)
        self.assertIsNone(result["estimated_water"])
        self.assertIsNone(self.step(9220,False)["estimated_water"])

    def test_breaks_in_heating_cover_target_occupancy_or_packets(self):
        for changes,signal,gap in (
            ({"spa_physical_heating":True},None,30),
            ({"spa_physical_target":28.5},None,30),
            ({"spa_status":"stale_packet"},None,30),
            ({},("lid","open"),30),
            ({},("people",True),30),
            ({},None,120)):
            with self.subTest(changes=changes,signal=signal,gap=gap):
                self.e.reset()
                self.anchor()
                if signal: setattr(self.signals,*signal)
                result=self.step(130+gap,False,**changes)
                self.assertIsNone(result["estimated_water"])
                if signal: setattr(self.signals,signal[0],"closed" if signal[0]=="lid" else False)
                self.assertIsNone(self.step(160+gap,False)["estimated_water"])

    def test_next_circulation_compares_estimate_without_training(self):
        self.anchor()
        for t in range(160,3731,30):
            self.step(t,False,None)
        self.step(3760,True,36.5)
        r=self.step(3790,True,36.5)
        self.assertEqual(r["cooling_estimate_checks"],1)
        self.assertIsNotNone(r["cooling_estimate_mae"])
        r=self.step(3820,False,None)
        self.assertEqual(r["estimated_water_age"],30)
        self.assertLess(r["estimated_water"],36.5+.01)

    def test_explicitly_mapped_circulation_fallback_is_distinguished(self):
        self.signals.circulation=True
        self.step(100,None)
        self.step(130,None)
        self.signals.circulation=False
        r=self.step(160,None,None)
        self.assertEqual(r["cooling_estimate_source"],"mapped_circulation")
        self.assertIsNotNone(r["estimated_water"])
        self.assertIsNone(self.step(190,False,None)["estimated_water"])

    def test_unexpected_numeric_change_invalidates_estimate(self):
        self.anchor()
        self.assertIsNotNone(self.step(160,False)["estimated_water"])
        self.assertIsNone(self.step(190,False,33)["estimated_water"])
        self.assertIsNone(self.step(220,False,None)["estimated_water"])

    def test_numeric_report_in_first_off_packet_can_anchor(self):
        self.step(100,True,None)
        self.step(130,True,None)
        r=self.step(160,False,37)
        self.assertEqual(r["estimated_water"],37)
        self.assertEqual(r["estimated_water_age"],0)
        self.assertEqual(self.step(190,False,37)["estimated_water_age"],30)

    def test_unsettled_cycle_cannot_anchor_from_off_packet(self):
        self.step(100,True,None)
        self.assertIsNone(self.step(130,False,37)["estimated_water"])

    def test_changed_numeric_off_report_renews_anchor_only_once(self):
        self.anchor()
        r=self.step(160,False,36.5)
        self.assertEqual(r["estimated_water"],36.5)
        self.assertEqual(self.step(190,False,36.5)["estimated_water_age"],30)

    def test_duplicate_packet_does_not_reset_or_extend_anchor(self):
        self.anchor()
        first=self.step(160,False)
        self.assertTrue(first["spa_water_report_may_be_held"])
        self.assertEqual(self.step(160,False),first)
        self.assertEqual(self.step(190,False)["estimated_water_age"],60)
        self.assertIsNone(self.step(190,True)["estimated_water"])

    def test_held_report_distinguished_from_missing_and_changed(self):
        self.anchor()
        self.assertTrue(self.step(160,False)["spa_water_report_may_be_held"])
        self.assertFalse(self.step(190,False,None)["spa_water_report_may_be_held"])
        self.assertFalse(self.step(220,False,36.5)["spa_water_report_may_be_held"])

    def test_expired_estimate_does_not_reclassify_held_report_as_reliable(self):
        self.anchor()
        for t in range(160,9221,30):
            result=self.step(t,False,37)
        self.assertIsNone(result["estimated_water"])
        self.assertTrue(result["spa_water_report_may_be_held"])
        result=self.step(9250,False,37)
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.step(9280,True,36)
        result=self.step(9310,True,36)
        self.assertEqual(result["cooling_estimate_status"],"circulation_sample")
        self.assertFalse(result["spa_water_report_may_be_held"])

    def test_common_sampling_evidence_can_anchor_a_late_off_report_once(self):
        self.step(100,True,None,spa_water_sampling="flow_water_unknown")
        self.step(125,True,None,spa_water_sampling="flow_water_unknown")
        self.step(130,False,None,spa_water_sampling="water_unknown")
        r=self.step(145,False,37,spa_water_sampling="post_flow_report")
        self.assertEqual(r["estimated_water"],37)
        self.assertEqual(r["estimated_water_age"],0)
        self.assertFalse(r["spa_water_report_may_be_held"])
        self.assertEqual(self.step(150,False,37,spa_water_sampling="idle_report_unverified")["estimated_water_age"],5)
        r=self.step(155,False,37.5,spa_water_sampling="idle_report_unverified")
        self.assertEqual(r["estimated_water_age"],10)

    def test_explicit_unqualified_packet_never_anchors_from_internal_settle_timer(self):
        self.step(100,True,37,spa_water_sampling="flow_settling")
        r=self.step(130,True,37,spa_water_sampling="flow_settling")
        self.assertEqual(r["cooling_estimate_status"],"waiting_for_circulation_sample")
        self.assertIsNone(self.step(160,False,37.5,spa_water_sampling="idle_report_unverified")["estimated_water"])

    def test_startup_waiting_and_reset_without_anchor_do_not_count_a_loss(self):
        r=self.step(100,False)
        self.assertEqual(r["cooling_last_reset_reason"],"startup")
        self.assertIsNone(r["cooling_last_anchor_loss_reason"])
        self.assertEqual(r["cooling_anchor_loss_count"],0)
        r=self.step(130,False,spa_status="stale_packet")
        self.assertEqual(r["cooling_last_reset_reason"],"physical_packet_unavailable")
        self.assertEqual(r["cooling_anchor_loss_count"],0)
        r=self.step(160,False)
        self.assertEqual(r["cooling_estimate_status"],"waiting_for_circulation_sample")
        self.assertEqual(r["cooling_last_reset_reason"],"physical_packet_unavailable")

    def test_anchor_loss_reason_survives_waiting_and_repeated_reset(self):
        self.anchor()
        self.step(160,False)
        r=self.step(190,False,spa_status="stale_packet")
        self.assertEqual(r["cooling_last_anchor_loss_reason"],"physical_packet_unavailable")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
        self.assertIsNone(r["estimated_water"])
        self.signals.lid=None
        r=self.step(220,False)
        self.assertEqual(r["cooling_last_reset_reason"],"lid_not_confirmed_closed")
        self.assertEqual(r["cooling_last_anchor_loss_reason"],"physical_packet_unavailable")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
        self.signals.lid="closed"
        r=self.step(250,False)
        self.assertEqual(r["cooling_estimate_status"],"waiting_for_circulation_sample")
        self.assertEqual(r["cooling_last_reset_reason"],"lid_not_confirmed_closed")
        self.step(280,True)
        r=self.step(310,True)
        self.assertEqual(r["cooling_estimate_status"],"circulation_sample")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
        r=self.step(340,False,spa_physical_target=28.5)
        self.assertEqual(r["cooling_anchor_loss_count"],2)
        self.assertEqual(r["cooling_last_anchor_loss_reason"],"setpoint_changed")
        self.assertIsNone(r["estimated_water"])

    def test_diagnostic_reasons_for_occupancy_heater_gap_and_model(self):
        for reason,changes,signal,gap,model in (
            ("occupancy_not_confirmed_clear",{},("people",None),30,False),
            ("heater_not_confirmed_off",{"spa_physical_heating":True},None,30,False),
            ("jets_not_confirmed_off",{"spa_physical_pump1":"Low"},None,30,False),
            ("packet_continuity_lost",{},None,120,False),
            ("ambient_or_model_unavailable",{},None,30,True)):
            with self.subTest(reason=reason):
                self.setUp()
                self.anchor()
                if signal: setattr(self.signals,*signal)
                if model: self.model["cooling_count"]=0
                r=self.step(130+gap,False,**changes)
                self.assertEqual(r["cooling_last_anchor_loss_reason"],reason)
                self.assertEqual(r["cooling_anchor_loss_count"],1)
                self.assertIsNone(r["estimated_water"])

    def test_expiry_and_unexpected_change_are_counted_once(self):
        self.anchor()
        for t in range(160,9191,30):
            r=self.step(t,False,None)
        self.assertEqual(r["cooling_last_anchor_loss_reason"],"anchor_expired")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
        self.setUp()
        self.anchor()
        # First off packet may legitimately refresh the anchor. Test an
        # unexpected *unqualified* change after that transition instead.
        self.step(160,False,37,spa_water_sampling="idle_report_unverified")
        r=self.step(190,False,33,spa_water_sampling="idle_report_unverified")
        self.assertEqual(r["cooling_last_anchor_loss_reason"],"unexpected_temperature_change")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
        r=self.step(220,False,33,spa_water_sampling="idle_report_unverified")
        self.assertEqual(r["cooling_anchor_loss_count"],1)
