import unittest
from custom_components.hottub_manager.episode_collection import Collector,Sample

class DisturbanceTests(unittest.TestCase):
    def sample(self,t,w): return Sample(t,w,10,False,"closed")
    def test_cold_topup_discards_partial_episode(self):
        c=Collector()
        for t in range(0,901,30):
            self.assertIsNone(c.push(self.sample(t,38)))
        self.assertIsNone(c.push(self.sample(930,36.5)))
        self.assertEqual(c.disturbances,1)
        self.assertEqual(c.samples,[])
        for t in range(960,2730,30):
            self.assertIsNone(c.push(self.sample(t,36.5)))
        self.assertEqual(c.samples,[])
        c.push(self.sample(2730,36.5))
        self.assertEqual(len(c.samples),1)
    def test_single_quantization_step(self):
        c=Collector()
        c.push(self.sample(0,38))
        c.push(self.sample(30,37.5))
        self.assertEqual(c.disturbances,0)
    def test_gradual_topup(self):
        c=Collector()
        for t in range(0,301,30):
            c.push(self.sample(t,38 if t<120 else 37.5 if t<240 else 37))
        self.assertGreater(c.disturbances,0)
    def test_hot_disturbance(self):
        c=Collector()
        c.push(self.sample(0,35))
        c.push(self.sample(30,36))
        self.assertEqual(c.disturbances,1)
    def test_reset(self):
        c=Collector()
        c.push(self.sample(0,38))
        c.push(self.sample(30,36))
        c.reset()
        self.assertIsNone(c.quarantine_until)
        self.assertEqual(c.disturbances,0)
