import unittest
from datetime import datetime,timezone
from custom_components.hottub_manager.telegram_commands import parse,planner_args

class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,5,10,tzinfo=timezone.utc)
    def parse(self,msg,**kw):
        return parse(msg,self.now,"Europe/London",**kw)
    def test_legacy_buttons(self):
        for cmd,action in (("/tub","status"),("/tub_sched_on","resume"),("/tub_sched_off","pause"),("/tub_temp_34","end"),("/chlorine_added","chlorine_ack")):
            self.assertEqual(self.parse(cmd).action,action)
    def test_clock(self):
        self.assertEqual(self.parse("/tub_time_08").start.day,6)
        self.assertEqual(self.parse("/tub_time_19").start.day,5)
    def test_combined(self):
        r=self.parse("Set the hot tub to 38.5°C at 08:00")
        self.assertEqual((r.action,r.target,r.start.day),("ready_by",38.5,6))
        self.assertEqual(planner_args(r,request_id="abc",revision=2)["id"],"telegram:abc")
    def test_limits(self):
        for msg in ("/tub_temp_41","/tub_temp_35","/tub_temp_38.2","set the hot tub to 38C at 25:00","/tub_temp_40; /alarm"):
            with self.assertRaises(ValueError): self.parse(msg)
    def test_minimum(self):
        with self.assertRaises(ValueError): self.parse("/tub_temp_36",minimum=37)
    def test_no_generic_dispatch(self):
        with self.assertRaises(ValueError): planner_args(self.parse("/chlorine_added"),request_id="abc",revision=0)
    def test_dst_gap(self):
        now=datetime(2026,3,29,0,tzinfo=timezone.utc)
        with self.assertRaises(ValueError): parse("set the hot tub to 38C at 01:30",now,"Europe/London")

    def test_dispatch_rejects_invalid_metadata(self):
        from dataclasses import replace

        request = self.parse("/tub_time_19")
        for req, ident, revision in (
            (request, "abc", True), (request, "a b", 0),
            (replace(request, start=None), "abc", 0),
        ):
            with self.subTest(identity=ident, revision=revision), self.assertRaises(ValueError):
                planner_args(req, request_id=ident, revision=revision)
        with self.assertRaises(ValueError):
            self.parse("x" * 161)
        with self.assertRaises(ValueError):
            self.parse("/tub", minimum=float("nan"))
        with self.assertRaises(ValueError):
            parse("/tub_time_19", self.now.replace(tzinfo=None), "UTC")

    def test_past_dst_gap_uses_next_calendar_day(self):
        now = datetime(2026, 3, 29, 12, tzinfo=timezone.utc)
        result = parse("set the hot tub to 38C at 01:30", now, "Europe/London")
        self.assertEqual((result.start.day, result.start.hour, result.start.minute), (30, 1, 30))
