import unittest
from custom_components.hottub_manager.episode_collection import Sample,Collector

class CollectorTests(unittest.TestCase):
    def test_episode(self):
        c=Collector()
        for i in range(30):
            self.assertIsNone(c.push(Sample(i*30,38-i/30,10,False,"closed")))
        e=c.push(Sample(900,37,10,False,"closed"))
        self.assertEqual(e.hours,.25)
        self.assertEqual(e.end_c,37)
        self.assertEqual(c.samples,[])
    def test_gap(self):
        c=Collector()
        c.push(Sample(0,38,10,False,"closed"))
        c.push(Sample(120,37,10,False,"closed"))
        self.assertEqual(len(c.samples),1)
    def test_transition(self):
        c=Collector()
        c.push(Sample(0,38,10,False,"closed"))
        c.push(Sample(30,38,10,True,"closed"))
        self.assertEqual(len(c.samples),1)
        c.push(None)
        self.assertEqual(c.samples,[])
    def test_cover_change(self):
        c=Collector()
        c.push(Sample(0,38,10,False,"closed"))
        c.push(Sample(30,38,10,False,"open_with_jets"))
        self.assertEqual(len(c.samples),1)
