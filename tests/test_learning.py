import unittest
from custom_components.hottub_manager.learning import Episode,estimate
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.activity_inputs import normalize_lid,normalize_binary,read_signals

class LearningTests(unittest.TestCase):
    def test_recover_coefficients(self):
        m=ThermalModel(.01,2.5,3)
        episodes=[Episode(38,m.temperature(38,a,4),a,4,False,"closed") for a in (5,7,10)]
        episodes += [Episode(34,m.temperature(34,a,1,1),a,1,True,"closed") for a in (5,7,10)]
        r=estimate(episodes)
        self.assertAlmostEqual(r["loss"],.01)
        self.assertAlmostEqual(r["gain"],2.5)
    def test_insufficient(self):
        self.assertIsNone(estimate([Episode(38,37,5,4,False,"closed")])["loss"])
    def test_profile_separation(self):
        self.assertIsNone(estimate([Episode(38,37,5,4,False,"open")]*3)["loss"])
    def test_unknown_inputs(self):
        self.assertIsNone(normalize_binary("unavailable"))
        self.assertIsNone(read_signals({},{}).people)
    def test_cover(self):
        self.assertEqual(normalize_lid("HalfOpen"),"half_open")
        self.assertIsNone(normalize_lid("unknown"))
