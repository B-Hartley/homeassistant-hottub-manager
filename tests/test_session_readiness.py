import unittest
from datetime import datetime,timedelta,timezone
from dataclasses import replace
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.session_readiness import SessionReadiness


class SessionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.audit=SessionReadiness()
        self.start=datetime(2026,12,14,6,tzinfo=timezone.utc)
        self.booking=Occurrence("morning",self.start,self.start+timedelta(minutes=30),38.5)
        self.physical={"spa_status":"fresh_high_range","spa_thermal_source":"packet",
            "spa_target_agreement":"match","spa_physical_target":38.5,
            "spa_physical_water":38,"spa_water_sampling":"flow_sample",
            "spa_sampling_uncertain":False,"spa_water_report_may_be_held":False,"spa_packet_age":0}

    def update(self,seconds,**physical):
        return self.audit.update(self.start+timedelta(seconds=seconds),self.booking,
                                 self.physical|physical)

    def test_latest_qualified_before_start_keeps_actual_shortfall(self):
        self.assertEqual(self.update(-180)["session_readiness_status"],"not_assessed")
        self.update(-15,spa_physical_water=37.5)
        result=self.update(0,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"sample_at_or_before_start")
        self.assertEqual(result["session_readiness_water"],37.5)
        self.assertEqual(result["session_readiness_shortfall"],1)
        self.assertEqual(result["session_readiness_offset_seconds"],-15)
        self.assertEqual(self.update(60,spa_physical_water=39),result)

    def test_packet_age_not_poll_time_determines_side_of_booking(self):
        result=self.update(2,spa_packet_age=5)
        self.assertEqual(result["session_readiness_status"],"sample_at_or_before_start")
        self.assertEqual(result["session_readiness_offset_seconds"],-3)

    def test_first_sample_after_start_is_not_claimed_as_on_time(self):
        self.update(0,spa_water_sampling="idle_report_unverified")
        result=self.update(60,spa_physical_water=39)
        self.assertEqual(result["session_readiness_status"],"sample_after_start")
        self.assertEqual(result["session_readiness_offset_seconds"],60)
        self.assertEqual(result["session_readiness_shortfall"],0)

    def test_estimates_stale_packets_and_held_water_do_not_prove_readiness(self):
        for changed in ({"spa_water_sampling":"idle_report_unverified"},
                        {"spa_water_report_may_be_held":True},
                        {"spa_sampling_uncertain":True},
                        {"spa_packet_age":11},{"spa_packet_age":-1},
                        {"spa_thermal_source":"legacy_entity"},
                        {"spa_target_agreement":"mismatch"},
                        {"spa_physical_water":None,"estimated_water":38.5}):
            with self.subTest(changed=changed):
                self.audit=SessionReadiness()
                self.update(-60,**changed)
                self.update(0,**changed)
                result=self.update(301,**changed)
                self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
                self.assertIsNone(result["session_readiness_water"])
                self.assertIsNone(result["session_readiness_shortfall"])

    def test_booking_edit_cancellation_and_window_do_not_reuse_old_sample(self):
        self.update(-60)
        self.audit.update(self.start-timedelta(seconds=30),None,self.physical)
        self.booking=replace(self.booking,target=39)
        result=self.update(301)
        self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
        self.assertEqual(result["session_readiness_target"],39)
        self.assertIsNone(result["session_readiness_water"])

    def test_completed_observation_is_retained_until_next_booking_assessment(self):
        result=self.update(0)
        self.booking=replace(self.booking,id="evening",start=self.start+timedelta(hours=13),
                             end=self.start+timedelta(hours=13,minutes=30))
        self.assertEqual(self.update(60),result)
        later=self.update(13*3600,spa_physical_water=39)
        self.assertEqual(later["session_readiness_water"],39)
        self.assertNotEqual(result["session_readiness_start"],later["session_readiness_start"])
