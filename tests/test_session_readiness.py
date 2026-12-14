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

    def test_earlier_report_is_context_not_readiness_or_shortfall(self):
        self.update(-3600,spa_physical_water=38.5)
        self.update(-1200,spa_physical_water=38)
        result=self.update(301,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
        self.assertIsNone(result["session_readiness_water"])
        self.assertIsNone(result["session_readiness_shortfall"])
        self.assertEqual(result["session_readiness_prior_water"],38)
        self.assertEqual(result["session_readiness_prior_offset_seconds"],-1200)
        self.assertEqual(result["session_readiness_prior_at"],self.start-timedelta(seconds=1200))

    def test_passive_prestart_report_can_fill_window_missed_by_main_poll(self):
        self.update(-60,spa_water_sampling="idle_report_unverified")
        self.audit.observe(self.start-timedelta(seconds=5),self.physical)
        result=self.update(10,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"sample_at_or_before_start")
        self.assertEqual(result["session_readiness_offset_seconds"],-5)
        self.assertIsNone(result["session_readiness_prior_water"])

    def test_passive_poststart_report_keeps_first_sample_and_earlier_context(self):
        self.update(-900,spa_physical_water=37.5)
        self.update(0,spa_water_sampling="idle_report_unverified")
        self.audit.observe(self.start+timedelta(seconds=10),self.physical)
        self.audit.observe(self.start+timedelta(seconds=20),self.physical|{"spa_physical_water":39})
        result=self.update(30,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"sample_after_start")
        self.assertEqual(result["session_readiness_offset_seconds"],10)
        self.assertEqual(result["session_readiness_water"],38)
        self.assertEqual(result["session_readiness_prior_water"],37.5)

    def test_context_expiration_and_booking_change(self):
        self.update(-5401)
        self.audit.observe(self.start-timedelta(seconds=5400),self.physical)
        self.update(-800,spa_physical_water=38.5)
        self.booking=replace(self.booking,target=39)
        result=self.update(301,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
        self.assertIsNone(result["session_readiness_prior_water"])

    def test_passive_held_or_outside_window_reports_are_not_used(self):
        self.update(-900,spa_water_sampling="idle_report_unverified")
        self.audit.observe(self.start-timedelta(seconds=600),self.physical|{"spa_water_report_may_be_held":True})
        self.audit.observe(self.start+timedelta(seconds=301),self.physical)
        result=self.update(310,spa_water_sampling="idle_report_unverified")
        self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
        self.assertIsNone(result["session_readiness_prior_water"])

    def test_observed_five_minute_booking_finalizes_after_dropping_from_schedule(self):
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=5))
        self.update(-900,spa_physical_water=37)
        self.update(30,spa_water_sampling="idle_report_unverified")
        result=self.audit.update(self.start+timedelta(seconds=301),None,self.physical)
        self.assertEqual(result["session_readiness_status"],"no_qualified_sample")
        self.assertEqual(result["session_readiness_start"],self.start)
        self.assertEqual(result["session_readiness_prior_water"],37)
        self.assertIsNone(result["session_readiness_water"])
        self.assertIsNone(result["session_readiness_shortfall"])

    def test_last_passive_report_before_short_booking_end_is_retained(self):
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=5))
        self.update(30,spa_water_sampling="idle_report_unverified")
        self.audit.observe(self.start+timedelta(seconds=295),self.physical)
        next_booking=replace(self.booking,id="later",start=self.start+timedelta(hours=2),
                             end=self.start+timedelta(hours=2,minutes=30))
        r=self.audit.update(self.start+timedelta(seconds=301),next_booking,self.physical)
        self.assertEqual(r["session_readiness_status"],"sample_after_start")
        self.assertEqual(r["session_readiness_offset_seconds"],295)

    def test_after_end_passive_packet_cannot_be_assigned_to_expired_booking(self):
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=5))
        self.update(30,spa_water_sampling="idle_report_unverified")
        self.audit.observe(self.start+timedelta(seconds=300),self.physical)
        r=self.audit.update(self.start+timedelta(seconds=301),None,self.physical)
        self.assertEqual(r["session_readiness_status"],"no_qualified_sample")
        self.assertIsNone(r["session_readiness_water"])

    def test_cancelled_or_unobserved_active_booking_not_inferred(self):
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=5))
        self.update(-60)
        r=self.audit.update(self.start+timedelta(seconds=301),None,self.physical)
        self.assertEqual(r["session_readiness_status"],"not_assessed")
        self.audit=SessionReadiness()
        self.update(10,spa_water_sampling="idle_report_unverified")
        r=self.audit.update(self.start+timedelta(seconds=20),None,self.physical)
        self.assertEqual(r["session_readiness_status"],"not_assessed")
        r=self.audit.update(self.start+timedelta(seconds=301),None,self.physical)
        self.assertEqual(r["session_readiness_status"],"not_assessed")

    def test_extension_does_not_close_pending_assessment_at_old_end(self):
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=5))
        self.update(10,spa_water_sampling="idle_report_unverified")
        self.booking=replace(self.booking,end=self.start+timedelta(minutes=15))
        r=self.update(300,spa_physical_water=39)
        self.assertEqual(r["session_readiness_status"],"sample_after_start")
        self.assertEqual(r["session_readiness_offset_seconds"],300)
