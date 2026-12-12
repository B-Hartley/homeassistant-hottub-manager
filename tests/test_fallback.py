import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.fallback import fallback
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.tariff_windows import Event

class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,7,18,tzinfo=timezone.utc)
        self.s=Occurrence("a",self.now+timedelta(hours=1),self.now+timedelta(hours=1.5),38.5)
    def test_due(self):
        self.assertEqual(fallback(self.now,self.s,36,1.8,"Europe/London")["target"],38.5)
    def test_wait(self):
        self.assertEqual(fallback(self.now,self.s,38,1.8,"Europe/London")["target"],28)
    def test_down(self):
        e=Event(self.now,self.now+timedelta(minutes=30),"down",True)
        self.assertEqual(fallback(self.now,self.s,36,1.8,"Europe/London",[e])["target"],28)
    def test_unknown(self):
        self.assertIsNone(fallback(self.now,self.s,None,1.8,"Europe/London")["target"])
    def test_no_booking(self):
        self.assertEqual(fallback(self.now,None,36,1.8,"Europe/London")["status"],"no_booking")
    def test_overnight_without_same_day_booking(self):
        now=datetime(2026,12,7,1,tzinfo=timezone.utc)
        start=now+timedelta(hours=25)
        s=Occurrence("a",start,start+timedelta(minutes=30),38.5)
        self.assertEqual(fallback(now,s,28,.1,"Europe/London")["target"],28)

    def test_no_booking_needs_no_thermal_inputs(self):
        r=fallback(self.now,None,None,None,"Europe/London")
        self.assertEqual((r["status"],r["target"],r["method"]),("no_booking",28,None))
        self.assertIsNone(r["heat_start"])
        self.assertEqual(fallback(self.now.replace(tzinfo=None),None,None,None,"Europe/London")["status"],"fallback_unavailable")

    def test_expired_booking_needs_no_thermal_inputs(self):
        s=Occurrence("a",self.now-timedelta(hours=2),self.now-timedelta(hours=1),38.5)
        self.assertEqual(fallback(self.now,s,None,None,"Europe/London")["status"],"no_booking")
