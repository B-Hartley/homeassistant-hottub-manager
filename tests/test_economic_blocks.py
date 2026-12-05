import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.economic_blocks import EconomicBlocks

class BlocksTests(unittest.TestCase):
    def setUp(self):
        self.b=EconomicBlocks()
        self.now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.end=self.now+timedelta(minutes=15)
    def tick(self,seconds,minutes,eligible=True,price=.1,water=36,target=38.5):
        now=self.now+timedelta(seconds=seconds)
        a={"status":"advisory","timeline":[{"start":now.isoformat(),"end":self.end.isoformat(),"allowed":True,"price":price,"heating_minutes":minutes}]}
        return self.b.update(now,a,water,"booking",target,eligible=eligible)
    def test_fixed_start(self):
        self.assertIsNone(self.tick(0,14))
        self.assertIsNone(self.tick(30,14.5))
        self.assertEqual(self.tick(60,0),38.5)
        self.assertEqual(self.tick(90,0),38.5)
    def test_safety_break(self):
        self.assertEqual(self.tick(0,15),38.5)
        self.assertIsNone(self.tick(30,14.5,False))
    def test_gap(self):
        self.assertEqual(self.tick(0,15),38.5)
        self.assertIsNone(self.tick(120,0))
    def test_price_change(self):
        self.assertEqual(self.tick(0,15),38.5)
        self.assertIsNone(self.tick(30,0,price=.3))
    def test_ceiling(self):
        self.assertEqual(self.tick(0,15),38.5)
        self.assertIsNone(self.tick(30,14.5,water=38.5))
        self.assertIsNone(self.tick(60,14,water=38))
    def test_changed_target(self):
        self.assertEqual(self.tick(0,15),38.5)
        self.assertIsNone(self.tick(30,0,target=37))
    def test_no_heat_block_stays_off(self):
        self.assertIsNone(self.tick(0,0))
        self.assertIsNone(self.tick(30,14.5))
    def test_unknown_eligibility(self):
        self.assertIsNone(self.tick(0,15,eligible=None))
