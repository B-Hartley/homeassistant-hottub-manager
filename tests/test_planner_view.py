import unittest
from datetime import datetime,timezone
from custom_components.hottub_manager.planner_view import snapshot
from custom_components.hottub_manager.schedule_settings import default_settings
from custom_components.hottub_manager.session_state import State,Booking

class PlannerViewTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,7,5,tzinfo=timezone.utc)
        self.settings=default_settings(38.5)
    def view(self,state=State()):
        return snapshot(self.settings,state,self.now,"Europe/London",35.5,40)
    def test_seven_days(self):
        r=self.view()
        self.assertEqual(len(r["days"]),7)
        self.assertEqual(sum(len(d["slots"]) for d in r["days"]),14)
        self.assertFalse(r["days"][1]["slots"][1]["enabled"])
    def test_exception(self):
        self.settings["overrides"]["2026-12-07"]={"0":{"target":37}}
        r=self.view()
        self.assertEqual(r["days"][0]["slots"][0]["target"],37)
        self.assertTrue(r["days"][0]["slots"][0]["overridden"])
        self.assertEqual(r["week"][0]["target"],38.5)
    def test_cancel(self):
        r=self.view(State(cancelled=("2026-12-07:0:0",)))
        self.assertTrue(r["days"][0]["slots"][0]["cancelled"])
        self.assertIsNone(r["days"][0]["slots"][0]["effective_start"])
        self.assertIsNotNone(r["days"][0]["slots"][1]["effective_start"])
    def test_extra(self):
        t=self.now.timestamp()+7200
        r=self.view(State(bookings=(Booking("once:test",t,t+1800,38),)))
        self.assertEqual(len(r["days"][0]["extra"]),1)
    def test_paused(self):
        self.assertTrue(self.view(State(paused=True,revision=4))["paused"])
