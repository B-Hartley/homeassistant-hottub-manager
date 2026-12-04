import unittest
from custom_components.hottub_manager.usage_history import Usage,summarize
from custom_components.hottub_manager.usage_tracker import UsageTracker
from custom_components.hottub_manager.activity import Signals
from custom_components.hottub_manager.session_state import Booking

class HistoryTests(unittest.TestCase):
    def test_summary(self):
        rows=[Usage(100,700,"half_open_no_jets",True),Usage(800,2000,"half_open_no_jets",False)]
        r=summarize(rows,3000,"Europe/London")
        self.assertEqual(r["count"],2)
        self.assertEqual(r["minutes"],30)
        self.assertEqual(r["profiles"]["half_open_no_jets"]["median_minutes"],15)
        self.assertEqual(r["booked_count"],1)
    def test_old_excluded(self):
        self.assertEqual(summarize([Usage(0,600,"auto",False)],40*86400,"UTC")["count"],0)
    def test_actual_finish_excludes_debounce(self):
        t=UsageTracker()
        for n in range(0,121,30): t.update(n,Signals(people=True,lid="half_open",jets=False))
        for n in range(150,331,30): r=t.update(n,Signals(people=False,lid="closed",jets=False))
        self.assertEqual(r.completed.end,150)
        self.assertEqual(r.completed.profile,"half_open_no_jets")
    def test_original_cap(self):
        t=UsageTracker()
        for n in range(0,301,30): t.update(n,Signals(people=True),Booking("a",0,300,38))
        for n in range(330,2101,30): r=t.update(n,Signals(people=True),Booking("a",0,2100,38))
        self.assertIsNone(r.extension_until)
    def test_next_session_cap(self):
        t=UsageTracker()
        for n in range(0,301,30): r=t.update(n,Signals(people=True),Booking("a",0,300,38),next_start=420)
        self.assertEqual(r.extension_until,420)
