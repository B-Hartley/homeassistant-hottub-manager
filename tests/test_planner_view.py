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
    def test_distinguishes_active_from_next(self):
        idle=self.view()
        self.assertIsNone(idle["active_session"])
        self.assertEqual(idle["next_session"]["id"],"2026-12-07:0:0")
        self.now=self.now.replace(hour=6,minute=10)
        active=self.view()
        self.assertEqual(active["active_session"]["id"],"2026-12-07:0:0")
        self.assertEqual(active["next_session"]["id"],"2026-12-07:0:1")
    def test_active_overnight_session(self):
        self.now=datetime(2026,12,8,0,10,tzinfo=timezone.utc)
        self.settings["overrides"]["2026-12-07"]={"1":{
            "start":"23:50","end":"00:20","end_day_offset":1}}
        result=self.view()
        self.assertEqual(result["active_session"]["id"],"2026-12-07:0:1")
        self.assertEqual(result["active_session"]["end"],"2026-12-08T00:20:00+00:00")
        self.assertEqual(result["next_session"]["id"],"2026-12-08:1:0")
    def test_cancelled_and_ended_are_not_active(self):
        self.now=self.now.replace(hour=6,minute=10)
        cancelled=self.view(State(cancelled=("2026-12-07:0:0",)))
        self.assertIsNone(cancelled["active_session"])
        self.assertEqual(cancelled["next_session"]["id"],"2026-12-07:0:1")
        self.now=self.now.replace(minute=30)
        self.assertIsNone(self.view()["active_session"])
    def test_no_session(self):
        for slot in self.settings["week"]:
            slot["enabled"]=False
        result=self.view()
        self.assertIsNone(result["active_session"])
        self.assertIsNone(result["next_session"])

    def test_future_skip_and_oneoff_restore_metadata(self):
        t=self.now.timestamp()+7200
        b=Booking("once:test",t,t+1800,38)
        slot="2026-12-07:0:0"
        slot_time=self.now.replace(hour=6).timestamp()
        r=self.view(State(bookings=(b,),cancelled=(b.id,slot),restorable=((b.id,t),(slot,slot_time))))
        self.assertTrue(r["days"][0]["slots"][0]["can_restore"])
        self.assertTrue(r["days"][0]["extra"][0]["can_restore"])
        self.assertTrue(r["days"][0]["extra"][0]["cancelled"])
        self.assertFalse(r["days"][0]["extra"][0]["editable"])
        self.assertFalse(self.view(State(cancelled=(slot,)))["days"][0]["slots"][0]["can_restore"])

    def test_oneoff_beyond_seven_day_grid_remains_visible(self):
        t=self.now.timestamp()+10*86400+7200
        r=self.view(State(bookings=(Booking("once:later",t,t+1800,38),)))
        self.assertEqual(len(r["days"]),7)
        self.assertEqual(r["later_bookings"][0]["id"],"once:later")
        self.assertTrue(r["later_bookings"][0]["editable"])
        self.assertEqual(r["later_bookings"][0]["duration_minutes"],30)

    def test_next_session_time_override_is_visible_without_changing_week(self):
        original=self.view()["next_session"]
        start=self.now.replace(hour=7).timestamp()
        state=State(bookings=(Booking(original["id"],start,start+1800,38.5),))
        result=self.view(state)
        self.assertTrue(result["next_session"]["rescheduled"])
        self.assertTrue(result["next_session"]["movable"])
        self.assertEqual(result["next_session"]["start"],"2026-12-07T07:00:00+00:00")
        self.assertTrue(result["days"][0]["slots"][0]["rescheduled"])
        self.assertEqual(result["week"][0]["start"],"06:00")
        self.assertEqual(result["days"][0]["slots"][0]["effective_start"],result["next_session"]["start"])
