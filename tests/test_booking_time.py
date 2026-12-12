import unittest
from datetime import datetime,timezone
from custom_components.hottub_manager.booking_time import local_booking_time


class LocalBookingTimeTests(unittest.TestCase):
    def test_home_timezone_resolves_summer_and_winter(self):
        self.assertEqual(local_booking_time("2026-07-15T19:00","Europe/London"),
                         datetime(2026,7,15,18,tzinfo=timezone.utc))
        self.assertEqual(local_booking_time("2026-12-15T19:00","Europe/London"),
                         datetime(2026,12,15,19,tzinfo=timezone.utc))
        self.assertEqual(local_booking_time("2026-07-15T19:00","UTC"),
                         datetime(2026,7,15,19,tzinfo=timezone.utc))

    def test_dst_gaps_and_repeated_times_rejected(self):
        for value in ("2026-03-29T01:30","2026-10-25T01:30"):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,"daylight-saving"):
                local_booking_time(value,"Europe/London")

    def test_only_precise_naive_local_input_accepted(self):
        for value in (None,"2026-07-15","2026-07-15T19:00Z","2026-07-15T19:00:00","2026-02-30T12:00","2026-7-5T9:00"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                local_booking_time(value,"Europe/London")
