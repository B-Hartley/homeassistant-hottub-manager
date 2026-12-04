import unittest
from datetime import datetime,date,timedelta
from dataclasses import replace
from zoneinfo import ZoneInfo
from custom_components.hottub_manager.policy import Context,decide
from custom_components.hottub_manager.tariff_windows import Event,tariff_at

class PolicyTests(unittest.TestCase):
    def setUp(self): self.c=Context(available=True,commissioned=True,observe_only=False,active_target=38.5)
    def test_observation(self):
        self.assertFalse(decide(replace(self.c,observe_only=True)).may_write)
    def test_commissioning(self):
        self.assertFalse(decide(replace(self.c,commissioned=False)).may_write)
    def test_grid_priority(self):
        self.assertEqual(decide(replace(self.c,power_down=True,boost=True,pulse=True)).target,28)
    def test_manual_priority(self):
        self.assertEqual(decide(replace(self.c,manual_finished=True,occupied=True,boost=True)).target,28)
    def test_occupied_no_pulse(self):
        self.assertEqual(decide(replace(self.c,pulse=True,occupied=True)).target,38.5)
    def test_no_occupancy_start(self):
        self.assertEqual(decide(replace(self.c,active_target=None,occupied=True,boost=True)).target,28)
    def test_maintenance(self):
        self.assertIsNone(decide(replace(self.c,maintenance=True)).target)
    def test_cap(self):
        self.assertFalse(decide(replace(self.c,active_target=41)).may_write)

class TariffTests(unittest.TestCase):
    def setUp(self): self.t=datetime(2026,12,7,23,45,tzinfo=ZoneInfo("Europe/London"))
    def test_ending_date(self):
        self.assertFalse(tariff_at(self.t,.07,.35,{self.t.date()}).preheat_eligible)
        self.assertTrue(tariff_at(self.t,.07,.35,{date(2026,12,8)}).preheat_eligible)
    def test_morning(self):
        t=self.t+timedelta(hours=4)
        self.assertTrue(tariff_at(t,.07,.35,{t.date()}).overnight)
        self.assertFalse(tariff_at(t,.07,.35,set()).preheat_eligible)
    def test_active(self):
        self.assertTrue(tariff_at(self.t,.07,.35,set(),active_session=True).preheat_eligible)
    def test_unconfirmed(self):
        e=Event(self.t,self.t+timedelta(hours=1),"up",False,0)
        self.assertEqual(tariff_at(self.t,.07,.35,set(),[e]).price,.07)
    def test_down_wins(self):
        events=[Event(self.t,self.t+timedelta(hours=1),k,True,0) for k in ("up","down")]
        self.assertFalse(tariff_at(self.t,.07,.35,{date(2026,12,8)},events).allowed)
    def test_free_no_booking(self):
        e=Event(self.t,self.t+timedelta(hours=1),"up",True,0)
        self.assertFalse(tariff_at(self.t,.07,.35,set(),[e]).preheat_eligible)
