import unittest
from custom_components.hottub_manager.thermostat_model import Hysteresis,simulate,candidates
from custom_components.hottub_manager.thermal import ThermalModel

class ThermostatTests(unittest.TestCase):
    def setUp(self):
        self.m=ThermalModel(.008,2.4,3)
    def test_hysteresis_holds_previous_state(self):
        b=Hysteresis()
        self.assertFalse(b.demand(37.75,38,False))
        self.assertTrue(b.demand(37.75,38,True))
        self.assertFalse(b.demand(37.5,38,False))
        self.assertTrue(b.demand(37,38,False))
        self.assertTrue(b.demand(38,38,True))
        self.assertFalse(b.demand(38.5,38,True))
    def test_no_heat_matches_model(self):
        t,on,minutes=simulate(self.m,38,10,28,False,15)
        self.assertAlmostEqual(t,self.m.temperature(38,10,.25))
        self.assertEqual(minutes,0)
    def test_full_heat(self):
        t,on,minutes=simulate(self.m,36,10,40,False,15)
        self.assertAlmostEqual(t,self.m.temperature(36,10,.25,1))
        self.assertEqual(minutes,15)
    def test_candidates_obey_range_and_resolution(self):
        rows=candidates(self.m,39.9,10,False,15,15,40)
        self.assertTrue(rows)
        for target,end,minutes in rows:
            self.assertTrue(28<=target<=40 and 28<=end<=40)
            self.assertEqual(target*2,round(target*2))
            self.assertTrue(0<=minutes<=15)
    def test_reject_invalid_band(self):
        with self.assertRaises(ValueError): Hysteresis(.1,.2)
    def test_rank_no_heat(self):
        rows=candidates(self.m,36,10,False,15,0,self.m.temperature(36,10,.25))
        self.assertEqual(rows[0][2],0)
    def test_rank_full_heat(self):
        rows=candidates(self.m,36,10,False,15,15,self.m.temperature(36,10,.25,1))
        self.assertEqual(rows[0][2],15)
