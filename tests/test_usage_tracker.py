import unittest
from custom_components.hottub_manager.usage_tracker import UsageTracker
from custom_components.hottub_manager.activity import Signals
from custom_components.hottub_manager.session_state import Booking

class UsageTests(unittest.TestCase):
    def setUp(self):
        self.t=UsageTracker()
        self.b=Booking("a",0,300,38)
        self.on=Signals(people=True,lid="half_open",jets=False)
    def feed(self,start,end,s,**kw):
        for n in range(start,end+1,30):
            r=self.t.update(n,s,self.b,**kw)
        return r
    def test_confirmation(self):
        self.assertEqual(self.feed(0,30,self.on).status,"waiting_for_confirmed_use")
        self.assertEqual(self.feed(60,60,self.on).status,"observed_use")
    def test_early_finish(self):
        self.feed(0,60,self.on)
        r=self.feed(90,270,Signals(people=False,lid="closed",jets=False))
        self.assertEqual(r.status,"suggest_early_finish")
    def test_unknown_not_finish(self):
        self.feed(0,60,self.on)
        self.assertEqual(self.feed(90,270,Signals(lid="closed",jets=False)).status,"observed_use")
    def test_extension(self):
        r=self.feed(0,300,self.on)
        self.assertEqual(r.extension_until,600)
        self.assertIsNone(self.feed(330,330,self.on,blocked=True).extension_until)
    def test_cap(self):
        r=self.feed(0,2070,self.on)
        self.assertEqual(r.extension_until,2100)
        self.assertIsNone(self.feed(2100,2100,self.on).extension_until)
    def test_lid(self):
        self.feed(0,60,self.on)
        self.assertTrue(self.feed(90,990,Signals(people=False,lid="open",jets=False)).lid_warning)
    def test_gap(self):
        self.feed(0,60,self.on)
        self.assertEqual(self.feed(180,180,self.on).status,"waiting_for_confirmed_use")
