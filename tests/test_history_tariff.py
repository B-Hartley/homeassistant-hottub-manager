import unittest
from custom_components.hottub_manager.history_import import Change,replay
from custom_components.hottub_manager.tariff_plan import Interval,optimize
from custom_components.hottub_manager.thermal import ThermalModel

class HistoryTests(unittest.TestCase):
    def test_replay(self):
        # A realistic gradual cooling episode, with fresh source readings.
        events=[]
        for t in range(0,14401,300):
            events.extend([Change(t,"water",38-t/14400),Change(t,"ambient",10),
                           Change(t,"heating",False),Change(t,"profile","closed")])
        episodes=replay(events,0,14400,{k:1000 for k in ("water","ambient","heating","profile")})
        self.assertEqual(len(episodes),1)
        self.assertAlmostEqual(episodes[0].end_c,37)
    def test_replay_rejects_abrupt_refill(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),
                Change(0,"profile","closed"),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:1000 for k in ("water","ambient","heating","profile")}),[])
    def test_unknown_breaks_episode(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),Change(0,"profile","closed"),Change(450,"profile",None),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:1000 for k in ("water","ambient","heating","profile")}),[])
    def test_expired_source(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),Change(0,"profile","closed"),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:60 for k in ("water","ambient","heating","profile")}),[])

class TariffTests(unittest.TestCase):
    def setUp(self): self.m=ThermalModel(.01,2.5,3)
    def test_cheap_preheat(self):
        p=optimize(self.m,36,[Interval(1,10,.05),Interval(1,10,.4,required_end=37)])
        self.assertIsNotNone(p)
        self.assertGreater(p.heating_hours[0],0)
        self.assertEqual(p.heating_hours[1],0)
    def test_power_down(self):
        p=optimize(self.m,36,[Interval(1,10,.05,False),Interval(1,10,.4,required_end=37)])
        self.assertIsNotNone(p)
        self.assertEqual(p.heating_hours[0],0)
    def test_impossible(self):
        self.assertIsNone(optimize(self.m,36,[Interval(1,10,.05,False,39)]))
    def test_two_sessions(self):
        p=optimize(self.m,37,[Interval(1,10,.05,required_end=38),Interval(1,10,.4,loss=.04),Interval(1,10,.05,required_end=38)])
        self.assertIsNotNone(p)
        self.assertGreaterEqual(p.temperatures[0],38)
        self.assertGreaterEqual(p.temperatures[2],38)
    def test_invalid_price(self):
        with self.assertRaises(ValueError): optimize(self.m,37,[Interval(1,10,-1)])
