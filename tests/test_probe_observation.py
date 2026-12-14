import unittest
from datetime import datetime,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.probe_observation import ProbeObservation


class ProbeObservationTests(unittest.TestCase):
    def setUp(self):
        self.probe=ProbeObservation()
        self.wall=datetime(2026,12,14,6,tzinfo=timezone.utc)
        self.probe.begin(100,self.wall,28)
        self.physical={"spa_status":"fresh_high_range","spa_thermal_source":"packet",
            "spa_native_mode":"ready","spa_target_agreement":"match","spa_physical_target":28,
            "spa_physical_pump1":"Off","spa_physical_pump2":"Off",
            "spa_physical_heating":False,"spa_circulation":False,
            "spa_water_sampling":"idle_report_unverified","spa_sampling_uncertain":True,
            "spa_water_report_may_be_held":True,"spa_physical_water":38}

    def observe(self,elapsed,*,quiet=True,stamp=None,seq=None,**changes):
        now=100+elapsed
        frame=SimpleNamespace(received=now if stamp is None else stamp,
                              sequence=elapsed+1 if seq is None else seq)
        self.probe.observe(now,frame,self.physical|changes,quiet=quiet)
        return self.probe.summary(now)

    def test_records_first_observed_flow_and_first_qualified_report_not_causality(self):
        self.observe(5)
        r=self.observe(10,spa_circulation=True,spa_water_sampling="flow_settling")
        self.assertEqual(r["measurement_observation_status"],"observing")
        self.assertEqual(r["measurement_observation_flow_seconds"],10)
        self.assertIsNone(r["measurement_observation_water"])
        for elapsed in range(15,65,5):
            r=self.observe(elapsed,spa_circulation=True,spa_water_sampling="flow_sample",
                           spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
            self.assertEqual(r["measurement_observation_status"],"observing")
            self.assertIsNone(r["measurement_observation_water"])
        r=self.observe(65,spa_circulation=True,spa_water_sampling="flow_sample",
            spa_sampling_uncertain=False,spa_water_report_may_be_held=False,
            spa_physical_heating=True,spa_physical_water=37.5)
        self.assertEqual(r["measurement_observation_status"],"qualified_report_observed")
        self.assertEqual(r["measurement_observation_target"],28)
        self.assertEqual(r["measurement_observation_water"],37.5)
        self.assertEqual(r["measurement_observation_sample_seconds"],65)
        self.assertEqual(r["measurement_observation_flow_span_seconds"],55)
        self.assertTrue(r["measurement_observation_heating_seen"])
        self.assertEqual(r["measurement_observation_at"],self.wall)
        self.assertEqual(self.observe(70,spa_physical_water=39),r)

    def test_flow_without_qualified_water_and_no_flow_are_distinct(self):
        for flow in (False,True):
            with self.subTest(flow=flow):
                self.probe.begin(100,self.wall,28)
                for seconds in range(5,121,5):
                    result=self.observe(seconds,spa_circulation=flow)
                self.assertEqual(result["measurement_observation_status"],
                    "circulation_only" if flow else "no_circulation_observed")
                self.assertIsNone(result["measurement_observation_water"])

    def test_missing_packets_and_gaps_are_unverified_not_failed_requests(self):
        self.assertEqual(self.probe.summary(121)["measurement_observation_status"],
                         "observation_interrupted")
        self.probe.begin(100,self.wall,28)
        self.observe(5)
        result=self.observe(26)
        self.assertEqual(result["measurement_observation_status"],"observation_interrupted")
        self.probe.begin(100,self.wall,28)
        self.probe.observe(105,None,self.physical,quiet=True)
        self.assertEqual(self.probe.summary(105)["measurement_observation_status"],
                         "observation_interrupted")

    def test_old_and_duplicate_frames_do_not_extend_coverage(self):
        r=self.observe(2,stamp=99,seq=1)
        self.assertEqual(r["measurement_observation_status"],"observing")
        self.observe(5,stamp=105,seq=2)
        self.observe(10,stamp=105,seq=2)
        self.assertEqual(self.probe.summary(126)["measurement_observation_status"],
                         "observation_interrupted")

    def test_target_mode_source_or_occupancy_change_interrupts(self):
        for changes in ({"spa_physical_target":28.5},{"spa_native_mode":"rest"},
                        {"spa_target_agreement":"mismatch"},{"spa_physical_pump1":"Low"},
                        {"spa_circulation":None},{"spa_physical_heating":None},
                        {"spa_status":"stale_packet"},{"spa_thermal_source":"legacy_entity"},
                        {"quiet":False}):
            with self.subTest(changes=changes):
                self.probe.begin(100,self.wall,28)
                self.observe(5)
                r=self.observe(10,**changes)
                self.assertEqual(r["measurement_observation_status"],"observation_interrupted")

    def test_source_sequence_reversal_interrupts(self):
        self.observe(5,seq=5)
        r=self.observe(10,seq=3)
        self.assertEqual(r["measurement_observation_status"],"observation_interrupted")

    def test_held_report_cannot_be_promoted_to_measurement(self):
        self.observe(5,spa_circulation=True)
        r=self.observe(10,spa_circulation=True,spa_water_sampling="flow_sample",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=True)
        self.assertIsNone(r["measurement_observation_water"])
        self.probe.interrupt()
        self.assertEqual(self.probe.summary(120)["measurement_observation_status"],
                         "observation_interrupted")

    def test_qualified_report_needs_observed_circulation(self):
        r=self.observe(5,spa_water_sampling="post_flow_report",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertIsNone(r["measurement_observation_water"])
        self.assertEqual(r["measurement_observation_status"],"observing")

    def test_new_trial_clears_previous_observation(self):
        for elapsed in range(5,61,5):
            self.observe(elapsed,spa_circulation=True,spa_water_sampling="flow_sample",
                         spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertEqual(self.probe.summary(160)["measurement_observation_status"],"qualified_report_observed")
        self.probe.begin(200,self.wall,28.5)
        r=self.probe.summary(200)
        self.assertEqual(r["measurement_observation_status"],"observing")
        self.assertEqual(r["measurement_observation_target"],28.5)
        self.assertIsNone(r["measurement_observation_water"])
        self.assertIsNone(r["measurement_observation_flow_seconds"])

    def test_post_flow_report_requires_observed_settled_cycle(self):
        for elapsed in range(5,61,5):
            r=self.observe(elapsed,spa_circulation=True)
        self.assertEqual(r["measurement_observation_flow_span_seconds"],55)
        self.assertIsNone(r["measurement_observation_water"])
        r=self.observe(65,spa_water_sampling="post_flow_report",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertEqual(r["measurement_observation_status"],"qualified_report_observed")
        self.assertEqual(r["measurement_observation_sample_seconds"],65)

    def test_short_bursts_cannot_be_combined_into_settled_flow(self):
        for elapsed in range(5,41,5):
            self.observe(elapsed,spa_circulation=True,spa_water_sampling="flow_sample",
                         spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        r=self.observe(45,spa_water_sampling="post_flow_report",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertIsNone(r["measurement_observation_water"])
        for elapsed in range(50,101,5):
            r=self.observe(elapsed,spa_circulation=True,spa_water_sampling="flow_sample",
                           spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertEqual(r["measurement_observation_flow_span_seconds"],50)
        self.assertIsNone(r["measurement_observation_water"])
        r=self.observe(105,spa_water_sampling="post_flow_report",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertEqual(r["measurement_observation_status"],"observing")
        self.assertIsNone(r["measurement_observation_water"])

    def test_new_short_cycle_cannot_borrow_previous_long_cycle(self):
        for elapsed in range(5,61,5):
            self.observe(elapsed,spa_circulation=True)
        self.observe(65)
        r=self.observe(70,spa_circulation=True,spa_water_sampling="flow_sample",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertEqual(r["measurement_observation_flow_span_seconds"],55)
        self.assertIsNone(r["measurement_observation_water"])
        r=self.observe(75,spa_water_sampling="post_flow_report",
                       spa_sampling_uncertain=False,spa_water_report_may_be_held=False)
        self.assertIsNone(r["measurement_observation_water"])
