import unittest
from custom_components.hottub_manager.thermostat_model import robust_candidates,Hysteresis
from custom_components.hottub_manager.thermal import ThermalModel

class RobustThermostatTests(unittest.TestCase):
    def setUp(self):
        self.m=ThermalModel(.008,2.4,3)
    def test_ambiguous_start_threshold(self):
        rows=robust_candidates(self.m,37.5,10,False,5,5,37.7)
        r=next(r for r in rows if r.target==38)
        self.assertGreater(r.heating_max,r.heating_min)
        self.assertEqual(r.heating_min,0)
        self.assertEqual(r.heating_max,5)
    def test_reliable_start_preferred(self):
        rows=robust_candidates(self.m,37.5,10,False,5,5,37.7)
        self.assertEqual(rows[0].target,38.5)
        self.assertEqual(rows[0].heating_min,5)
    def test_no_heat_allowed(self):
        rows=robust_candidates(self.m,37.5,10,False,5,0,37.5,heating_allowed=False)
        self.assertTrue(rows)
        self.assertTrue(all(r.heating_max==0 for r in rows))
        self.assertNotIn(38,[r.target for r in rows])
    def test_cap_in_all_hypotheses(self):
        rows=robust_candidates(self.m,39.9,10,True,15,15,40)
        self.assertTrue(rows)
        self.assertTrue(all(r.end_max<=40 for r in rows))
        self.assertNotIn(40,[r.target for r in rows])
    def test_empty_when_standby_conflicts_with_prohibition(self):
        self.assertEqual(robust_candidates(self.m,28,10,False,15,0,28,heating_allowed=False),[])
    def test_reject_empty_hypotheses(self):
        with self.assertRaises(ValueError):
            robust_candidates(self.m,37,10,False,5,5,37.2,bands=())
