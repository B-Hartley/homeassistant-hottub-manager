"""Keep invalid input and incomplete timelines out of advisory results."""

import unittest

from custom_components.hottub_manager.telemetry import telemetry
from custom_components.hottub_manager.thermal import ThermalModel, evening_candidates


class ForecastBoundaryTests(unittest.TestCase):
    def test_invalid_or_unreachable_targets(self):
        model = ThermalModel(0.04, 1, 2)
        for hours, target in ((-1, 38), (1, float("nan")), (12, 40)):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                model.late_heat(20, 0, hours, target)
        with self.assertRaises(ValueError):
            evening_candidates(model, 36, 10, 38, 0.1, 0.3, step=0)
        self.assertEqual(evening_candidates(model, 36, 0, 38, 0.1, 0.3), [])
        self.assertEqual(
            evening_candidates(model, 28, 28, 40, 0.1, 0.3, later_hours=1), []
        )

    def test_timeline_is_filtered_and_atomic(self):
        row = {
            "start": "12:00",
            "end": "12:30",
            "temperature": 36,
            "price": 0.3,
            "heating_minutes": 30,
        }
        result = telemetry({"forecast_timeline": [dict(row, private="hidden")]}, True)
        self.assertEqual(result["forecast_timeline"][0]["temperature"], 36)
        self.assertNotIn("private", result["forecast_timeline"][0])
        for bad in (None, dict(row, price=float("nan")), dict(row, start=None)):
            result = telemetry({"forecast_timeline": [row, bad]}, True)
            self.assertEqual(result["forecast_timeline"], [])

    def test_untrusted_history_is_rejected_before_replay(self):
        from custom_components.hottub_manager.history_import import Change, replay

        limits = {"water": 60, "ambient": 60, "heating": 60, "profile": 60}
        for events, end, ages in (
            ([], 0, limits),
            ([], 100, {}),
            ([Change(0, "unknown", 1)], 100, limits),
        ):
            with self.subTest(events=events, end=end), self.assertRaises(ValueError):
                replay(events, 0, end, ages)

    def test_corrupt_usage_is_never_counted(self):
        from custom_components.hottub_manager.usage_history import Usage

        for start, end in ((True, 3600), (100, 101), (0, float("inf"))):
            with self.assertRaises(ValueError):
                Usage(start, end, "auto", False)
