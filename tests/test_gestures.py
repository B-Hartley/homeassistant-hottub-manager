import unittest
from custom_components.hottub_manager.gestures import PendingWrite,gesture,scheduled_pulse,pulse_deadline

class GestureTests(unittest.TestCase):
    def g(self,previous,current,**kwargs):
        return gesture(previous,current,100,**({"origin":"verified_external"}|kwargs))
    def test_strict_finish(self):
        self.assertEqual(self.g(38,35),"finish")
        self.assertIsNone(self.g(38,35.5))
    def test_strict_use(self):
        self.assertEqual(self.g(38,40),"use_now")
        self.assertIsNone(self.g(38,39.5))
    def test_no_change(self):
        self.assertIsNone(self.g(40,40))
    def test_unknown_or_own(self):
        for origin in ("unknown","own","automation"):
            self.assertIsNone(self.g(38,40,origin=origin))
    def test_pending_write(self):
        p=PendingWrite(40,90,110)
        self.assertIsNone(self.g(38,40,pending=p))
        self.assertIsNone(self.g(38,28,pending=p))
    def test_old_write(self):
        self.assertEqual(self.g(38,40,pending=PendingWrite(28,70,90)),"use_now")
    def test_invalid(self):
        self.assertIsNone(self.g(38,float("nan")))
        self.assertIsNone(self.g(38,41))

class PulseTests(unittest.TestCase):
    def eligible(self,now,**kwargs):
        return scheduled_pulse(now,1000,2800,**({"commissioned":True}|kwargs))
    def test_window(self):
        self.assertFalse(self.eligible(879))
        self.assertTrue(self.eligible(880))
        self.assertTrue(self.eligible(999))
        self.assertFalse(self.eligible(1000))
    def test_guards(self):
        for flag in ("already_consumed","blocked","occupied","paused"):
            self.assertFalse(self.eligible(900,**{flag:True}))
        self.assertFalse(self.eligible(900,commissioned=False))
    def test_deadline(self):
        self.assertEqual(pulse_deadline(950,1000,2800),1000)
        with self.assertRaises(ValueError):
            pulse_deadline(1000,1000,2800)
