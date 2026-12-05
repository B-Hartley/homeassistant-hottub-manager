import unittest
from custom_components.hottub_manager.lighting_intent import acknowledgement,PatioIntent

class LightingTests(unittest.TestCase):
    def test_flash(self):
        self.assertEqual(acknowledgement("use_now",accepted=True,light_off=True,occupied=False).count,1)
        self.assertEqual(acknowledgement("end",accepted=True,light_off=True,occupied=False).count,2)
        self.assertIsNone(acknowledgement("end",accepted=True,light_off=False,occupied=False))
        self.assertIsNone(acknowledgement("end",accepted=True,light_off=True,occupied=None))
    def finish(self,p,**kw):
        args=dict(confirmed=True,dark=True,light_off=True,enabled=True,ownership="abc")
        return p.finish(100,"session",**{**args,**kw})
    def test_timeout(self):
        p=PatioIntent()
        self.assertEqual(self.finish(p),"turn_on")
        self.assertIsNone(p.tick(399,light_on=True,ownership="abc",enabled=True))
        self.assertEqual(p.tick(400,light_on=True,ownership="abc",enabled=True),"turn_off")
        self.assertIsNone(self.finish(p))
    def test_already_on(self):
        p=PatioIntent()
        self.assertIsNone(self.finish(p,light_off=False))
        self.assertIsNone(p.tick(400,light_on=True,ownership="abc",enabled=True))
    def test_manual_override(self):
        p=PatioIntent()
        self.finish(p)
        self.assertIsNone(p.tick(200,light_on=True,ownership="manual",enabled=True))
        self.assertIsNone(p.tick(400,light_on=True,ownership="abc",enabled=True))
    def test_unknown_dark(self):
        self.assertIsNone(self.finish(PatioIntent(),dark=None))
    def test_restart(self):
        p=PatioIntent()
        self.assertIsNone(p.tick(400,light_on=True,ownership="abc",enabled=True))
