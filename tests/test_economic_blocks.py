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

    def thermostat_tick(self,seconds,target,price=.1,eligible=True,allowed=True):
        now=self.now+timedelta(seconds=seconds)
        a={"status":"advisory","method":"thermostat","target":target,
           "timeline":[{"start":now.isoformat(),"end":self.end.isoformat(),
           "allowed":allowed,"price":price,"heating_minutes":0,"setpoint":target}]}
        return self.b.update(now,a,36,"booking",38.5,eligible=eligible)
    def test_thermostat_target_stays_fixed_within_boundary(self):
        self.assertEqual(self.thermostat_tick(0,39),39)
        self.assertEqual(self.thermostat_tick(30,38.5),39)
        self.assertEqual(self.thermostat_tick(60,28),39)
        self.end+=timedelta(minutes=15)
        self.assertEqual(self.thermostat_tick(900,28),28)
    def test_thermostat_permission_and_price_invalidate_commitment(self):
        self.assertEqual(self.thermostat_tick(0,39),39)
        self.assertEqual(self.thermostat_tick(30,28,price=.3),28)
        self.assertIsNone(self.thermostat_tick(60,39,price=.3,allowed=False))
        self.assertEqual(self.thermostat_tick(90,38.5,price=.3),38.5)
        self.assertIsNone(self.thermostat_tick(120,39,eligible=False))
    def test_thermostat_invalid_target_clears_commitment(self):
        self.assertEqual(self.thermostat_tick(0,39),39)
        self.assertIsNone(self.thermostat_tick(30,39.3))
        self.assertEqual(self.thermostat_tick(60,28),28)
    def test_thermostat_and_ideal_duty_do_not_share_commitments(self):
        self.assertEqual(self.thermostat_tick(0,39),39)
        self.assertIsNone(self.tick(30,0))
        self.assertEqual(self.thermostat_tick(60,38),38)
