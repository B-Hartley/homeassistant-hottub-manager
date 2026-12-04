import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.session_bridge import bookings,occurrences
from custom_components.hottub_manager.session_state import State,apply

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,1,1,6,tzinfo=timezone.utc)
        self.a=Occurrence("a",self.now,self.now+timedelta(minutes=30),38)
        self.b=Occurrence("b",self.now+timedelta(hours=13),self.now+timedelta(hours=13.5),39)
        self.week=(self.a,self.b)
    def test_round_trip(self):
        self.assertEqual(occurrences(State(),self.week,self.now),self.week)
    def test_cancel_updates_plan(self):
        s=apply(State(),"end",self.now.timestamp(),bookings(self.week),expected_revision=0)
        self.assertEqual(occurrences(s,self.week,self.now),(self.b,))
    def test_extension_updates_plan(self):
        s=apply(State(),"extend",self.now.timestamp(),bookings(self.week),expected_revision=0)
        self.assertEqual(occurrences(s,self.week,self.now)[0].end,self.a.end+timedelta(minutes=15))
