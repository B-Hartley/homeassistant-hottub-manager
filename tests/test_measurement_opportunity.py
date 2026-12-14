import unittest
from datetime import datetime,timedelta,timezone
from dataclasses import replace
from zoneinfo import ZoneInfo
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.measurement_opportunity import preview


class MeasurementOpportunityTests(unittest.TestCase):
    def setUp(self):
        self.start=datetime(2026,12,14,19,tzinfo=timezone.utc)
        self.due=self.start-timedelta(hours=5)
        self.booking=Occurrence("evening",self.start,self.start+timedelta(minutes=30),38.5)
        self.physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
            "spa_thermal_source":"packet","spa_native_mode":"ready","spa_packet_age":0,
            "spa_physical_target":28,"spa_physical_pump1":"Off","spa_physical_pump2":"Off",
            "spa_physical_heating":False,"spa_circulation":False,"spa_physical_water":38,
            "spa_water_sampling":"idle_report_unverified","spa_sampling_uncertain":True,
            "spa_water_report_may_be_held":True}
        self.timing={"native_schedule_start":self.due,
            "native_schedule_basis":"standby_assumption","native_schedule_committed":False}

    def check(self,now,*,physical=None,timing=None,session=None,**kw):
        return preview(now,self.booking if session is None else session,
                       self.physical if physical is None else physical,
                       self.timing if timing is None else timing,
                       **({"paused":False,"grid_clear":True,"quiet":True}|kw))

    def test_preheat_window_finishes_two_minutes_before_unchanged_due(self):
        result=self.check(self.due-timedelta(minutes=6))
        self.assertEqual(result["measurement_preheat_status"],"preview_pending")
        self.assertEqual(result["measurement_preheat_at"],self.due-timedelta(minutes=5))
        self.assertEqual(result["measurement_preheat_deadline"],self.due-timedelta(minutes=2))
        for minutes in (5,4,3,2):
            r=self.check(self.due-timedelta(minutes=minutes))
            self.assertEqual(r["measurement_preheat_status"],"candidate_only")
            self.assertEqual(r["measurement_booking_status"],"preview_pending")
        self.assertEqual(self.check(self.due-timedelta(seconds=119))["measurement_preheat_status"],"window_closed")
        self.assertEqual(self.check(self.due)["measurement_preheat_status"],"window_closed")
        self.assertEqual(self.timing["native_schedule_start"],self.due)

    def test_preheat_does_not_interrupt_commitment_or_qualified_timing(self):
        now=self.due-timedelta(minutes=4)
        self.assertEqual(self.check(now,timing=self.timing|{"native_schedule_committed":True})["measurement_preheat_status"],"preheat_committed")
        self.assertEqual(self.check(now,timing=self.timing|{"native_schedule_basis":"provisional_cooling_lower"})["measurement_preheat_status"],"provisional_estimate_available")
        measured=self.physical|{"spa_water_sampling":"flow_sample",
            "spa_sampling_uncertain":False,"spa_water_report_may_be_held":False,
            "spa_circulation":True}
        self.assertEqual(self.check(now,physical=measured)["measurement_preheat_status"],"qualified_report_available")

    def test_booking_window_respects_recent_qualified_report(self):
        now=self.start-timedelta(minutes=3)
        r=self.check(now)
        self.assertEqual(r["measurement_booking_status"],"candidate_only")
        self.assertEqual(r["measurement_booking_at"],now)
        self.assertEqual(r["measurement_booking_deadline"],self.start-timedelta(minutes=2))
        r=self.check(now,prior_at=self.start-timedelta(minutes=4))
        self.assertEqual(r["measurement_booking_status"],"qualified_report_available")
        self.assertIsNone(r["measurement_booking_at"])
        for prior in (self.start-timedelta(minutes=6),self.start,self.start.replace(tzinfo=None)):
            self.assertEqual(self.check(now,prior_at=prior)["measurement_booking_status"],"candidate_only")
        self.assertEqual(self.check(self.start-timedelta(seconds=119))["measurement_booking_status"],"window_closed")
        self.assertEqual(self.check(self.start)["measurement_booking_status"],"window_closed")

    def test_blocked_conditions_never_present_a_candidate(self):
        now=self.due-timedelta(minutes=4)
        for changes,expected in (({"spa_status":"stale_packet"},"physical_unverified"),
             ({"spa_native_mode":"rest"},"physical_unverified"),
             ({"spa_target_agreement":"mismatch"},"physical_unverified"),
             ({"spa_packet_age":11},"physical_unverified"),
             ({"spa_circulation":True},"circulation_in_progress"),
             ({"spa_physical_heating":True},"heating_in_progress"),
             ({"spa_circulation":None},"idle_unverified"),
             ({"spa_physical_pump1":"High"},"idle_unverified")):
            with self.subTest(changes=changes):
                self.assertEqual(self.check(now,physical=self.physical|changes)["measurement_preheat_status"],expected)
        for kwargs,expected in (({"quiet":None},"occupancy_or_lid_unverified"),
                               ({"quiet":False},"occupancy_or_lid_unverified"),
                               ({"grid_clear":False},"grid_unverified_or_blocked"),
                               ({"paused":True},"paused")):
            self.assertEqual(self.check(now,**kwargs)["measurement_preheat_status"],expected)

    def test_invalid_and_missing_times_fail_closed(self):
        now=self.due-timedelta(minutes=4)
        self.assertEqual(self.check(now,timing=self.timing|{"native_schedule_start":None})["measurement_preheat_status"],"timing_unavailable")
        self.assertEqual(self.check(now,timing=self.timing|{"native_schedule_start":self.start+timedelta(minutes=1)})["measurement_preheat_status"],"timing_unavailable")
        r=preview(now,None,self.physical,self.timing,paused=False,grid_clear=True,quiet=True)
        self.assertEqual(r["measurement_booking_status"],"no_booking")
        self.assertEqual(self.check(now.replace(tzinfo=None))["measurement_booking_status"],"no_booking")

    def test_dst_fold_preview_uses_absolute_time(self):
        london=ZoneInfo("Europe/London")
        start=datetime(2026,10,25,1,2,tzinfo=london,fold=1)
        # Arithmetic on a fold=1 wall time resets fold to zero. Construct the
        # end from an elapsed UTC interval, not the earlier occurrence.
        end=(start.astimezone(timezone.utc)+timedelta(minutes=30)).astimezone(london)
        booking=replace(self.booking,start=start,end=end)
        now=start.astimezone(timezone.utc)-timedelta(minutes=3)
        r=self.check(now.astimezone(london),session=booking,
                     timing=self.timing|{"native_schedule_committed":True})
        self.assertEqual(r["measurement_booking_status"],"candidate_only")
        self.assertEqual(r["measurement_booking_at"],now)
        self.assertEqual(r["measurement_booking_deadline"],now+timedelta(minutes=1))
