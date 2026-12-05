import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from custom_components.hottub_manager.pulse_shadow import PulseShadow

class PulseTests(unittest.TestCase):
    def setUp(self):
        self.start=datetime(2026,1,1,10,tzinfo=timezone.utc)
        self.b=SimpleNamespace(id="a",start=self.start,end=self.start+timedelta(minutes=30),target=38.5)
        self.p=PulseShadow()
    def tick(self,s,eligible=True,active=False,paused=False):
        return self.p.update(self.start+timedelta(seconds=s),self.b,eligible=eligible,active=active,paused=paused)
    def test_window(self):
        self.assertFalse(self.tick(-150))
        self.assertTrue(self.tick(-120))
        self.assertTrue(self.tick(-60))
        self.assertFalse(self.tick(0,active=True))
    def test_restart_inside_window(self):
        self.assertFalse(self.tick(-90))
        self.assertFalse(self.tick(-60))
    def test_interruption(self):
        self.tick(-150)
        self.assertTrue(self.tick(-120))
        self.assertFalse(self.tick(-90,False))
        self.assertFalse(self.tick(-60))
    def test_gap(self):
        self.tick(-240)
        self.assertFalse(self.tick(-120))
    def test_blocked_on_entry(self):
        self.tick(-150)
        self.assertFalse(self.tick(-120,False))
        self.assertFalse(self.tick(-90))
