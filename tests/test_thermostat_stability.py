import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.economic_blocks import EconomicBlocks

class ThermostatStabilityTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,6,5,0,tzinfo=timezone.utc)
        self.end=self.now+timedelta(minutes=15)
        self.b=EconomicBlocks()
    def tick(self,seconds,target,eligible=True,price=.07,allowed=True,booking="a",end=None):
        now=self.now+timedelta(seconds=seconds)
        a={"status":"advisory","method":"thermostat","target":target,"timeline":[{
            "start":now.isoformat(),"end":(end or self.end).isoformat(),
            "price":price,"allowed":allowed,"heating_minutes":0,"setpoint":target}]}
        return self.b.update(now,a,38,booking,38.5,eligible=eligible)
    def test_replan_same_window_does_not_cycle(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertEqual(self.tick(30,28),39)
        self.assertEqual(self.tick(60,39.5),39)
    def test_permission_loss_discards_commitment(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertIsNone(self.tick(30,28,allowed=False))
        self.assertEqual(self.tick(60,28),28)
    def test_tariff_change_replans(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertEqual(self.tick(30,28,price=.35),28)
    def test_booking_change_replans(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertEqual(self.tick(30,28,booking="b"),28)
    def test_gap_discards_commitment(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertEqual(self.tick(120,28),28)
    def test_next_interval_replans(self):
        self.assertEqual(self.tick(0,39),39)
        self.assertEqual(self.tick(900,28,end=self.end+timedelta(minutes=15)),28)
