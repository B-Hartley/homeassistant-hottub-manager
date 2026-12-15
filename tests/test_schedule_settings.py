import unittest
import json
from datetime import date
from custom_components.hottub_manager.schedule_settings import default_settings, validate_settings, expand

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.s=default_settings(38.5)
    def validate(self):
        return validate_settings(self.s,35.5,40,"Europe/London")
    def test_round_trip(self):
        self.s=json.loads(json.dumps(self.s))
        self.validate()
        self.assertEqual(len(expand(self.s,date(2026,12,7),7,"Europe/London",35.5,40)),9)
    def test_override(self):
        self.s["overrides"]["2026-12-07"]={"0":{"enabled":False},"1":{"target":37}}
        self.validate()
        events=expand(self.s,date(2026,12,7),8,"Europe/London",35.5,40)
        self.assertEqual(events[0].target,37)
        self.assertEqual(events[-2].target,38.5)
    def test_overlap(self):
        self.s["overrides"]["2026-12-07"]={"1":{"start":"06:15","end":"06:45"}}
        with self.assertRaises(ValueError): self.validate()
    def test_cross_day_overlap(self):
        self.s["overrides"]["2026-12-06"]={"1":{"start":"23:00","end":"04:00","end_day_offset":1}}
        self.s["overrides"]["2026-12-07"]={"0":{"start":"03:00","end":"04:00"}}
        with self.assertRaises(ValueError): self.validate()
    def test_invalid_target(self):
        self.s["week"][0]["target"]=41
        with self.assertRaises(ValueError): self.validate()
    def test_invalid_profile(self):
        self.s["week"][0]["profile"]="invalid"
        with self.assertRaises(ValueError): self.validate()
    def test_enable_disabled(self):
        self.s["overrides"]["2026-12-08"]={"1":{"enabled":True,"profile":"open_with_jets"}}
        self.validate()
        self.assertEqual(len(expand(self.s,date(2026,12,8),1,"Europe/London",35.5,40)),2)

    def test_reject_malformed_documents(self):
        for patch in ({"unexpected": 1}, {"week": []}, {"overrides": []},
                      {"overrides": {"1999-12-31": {}}},
                      {"overrides": {"2026-12-07": {"0": {"index": 1}}}}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate_settings({**self.s, **patch}, 35.5, 40, "UTC")

    def test_reject_invalid_slot_types_and_times(self):
        for patch in ({"unknown": 1}, {"day": False}, {"index": True},
                      {"target": float("nan")}, {"target": "37"},
                      {"start": "9:00"}, {"start": "T0900"},
                      {"enabled": 1}, {"end_day_offset": True}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.s = default_settings(38.5)
                self.s["week"][0].update(patch)
                self.validate()

    def test_expansion_is_bounded(self):
        for days in (0, True, 15):
            with self.subTest(days=days), self.assertRaises(ValueError):
                expand(self.s, date(2026, 12, 7), days, "UTC", 35.5, 40)
