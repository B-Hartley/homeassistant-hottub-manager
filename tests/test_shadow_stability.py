import unittest
from custom_components.hottub_manager.shadow_control import Shadow,ShadowStability

class StabilityTests(unittest.TestCase):
    def test_chatter_withheld(self):
        s=ShadowStability()
        for t in range(0,600,30):
            r=s.update(t,Shadow(38.5,"planned_preheat","would_change") if t%60==0 else Shadow(28,"standby","would_change"))
            self.assertIsNone(r.target)
    def test_sustained(self):
        s=ShadowStability()
        p=Shadow(38.5,"planned_preheat","would_change")
        for t in range(0,180,30):
            self.assertIsNone(s.update(t,p).target)
        self.assertEqual(s.update(180,p),p)
        self.assertIsNone(s.update(210,Shadow(28,"standby","would_change")).target)
    def test_safety_immediate(self):
        s=ShadowStability()
        s.update(0,Shadow(38.5,"planned_preheat","would_change"))
        p=Shadow(28,"grid_constraint","would_change")
        self.assertEqual(s.update(30,p),p)
    def test_gap(self):
        s=ShadowStability()
        p=Shadow(38.5,"planned_preheat","would_change")
        s.update(0,p)
        self.assertIsNone(s.update(300,p).target)
    def test_session_immediate(self):
        s=ShadowStability()
        p=Shadow(38.5,"authorized_session","would_change")
        self.assertEqual(s.update(0,p),p)
