import unittest
from custom_components.hottub_manager.manual_attribution import ManualAttribution

class AttributionTests(unittest.TestCase):
    def setUp(self): self.a=ManualAttribution()
    def tick(self,t,target,**overrides):
        evidence=dict(verified=True,exclusive_writer=True,pending=False,own_write="none")
        evidence.update(overrides)
        return self.a.observe(t,target,**evidence)
    def test_candidate_only_with_continuity(self):
        self.assertEqual(self.tick(0,38.5),"baseline")
        self.assertEqual(self.tick(30,40),"external_candidate")
        self.assertEqual(self.tick(60,40),"unchanged")
    def test_own_write_is_not_external(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(30,40,own_write="acknowledged"),"own_write")
        self.assertEqual(self.tick(60,40),"unchanged")
    def test_pending_invalidates_baseline(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(30,40,pending=True),"unknown")
        self.assertEqual(self.tick(60,40),"baseline")
    def test_unknown_writer(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(30,40,exclusive_writer=None),"unknown")
        self.assertEqual(self.tick(60,40),"baseline")
    def test_gap(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(91,40),"baseline")
    def test_stale_and_uncertain_write(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(30,40,own_write="uncertain"),"unknown")
        self.assertEqual(self.tick(60,40,verified=False),"unknown")
        self.assertEqual(self.tick(90,40),"baseline")
