import unittest
from custom_components.hottub_manager.model_validation import Validator,Reading
from custom_components.hottub_manager.thermal import ThermalModel

class ValidationTests(unittest.TestCase):
    def test_frozen_model(self):
        v=Validator()
        m=ThermalModel(.01,2.5,1)
        for t in range(0,1801,30):
            v.observe(Reading(t,m.temperature(35,10,t/3600,1),10,True),.01 if t==0 else .02,2.5 if t==0 else 4)
        s=v.summary()
        self.assertEqual(s["validation_heating_count"],1)
        self.assertAlmostEqual(s["validation_heating_mae"],0)
    def test_gap(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(Reading(1800,34,10,False),.01,2.5)
        self.assertEqual(v.summary()["validation_cooling_count"],0)
    def test_unknown(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(None)
        self.assertIsNone(v.start)
    def test_abrupt(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(Reading(30,33,10,False),.01,2.5)
        self.assertEqual(v.summary()["validation_cooling_count"],0)
    def test_bias(self):
        v=Validator()
        for t in range(0,1801,30):
            v.observe(Reading(t,35,10,False),.01,2.5)
        self.assertGreater(v.summary()["validation_cooling_bias"],0)
