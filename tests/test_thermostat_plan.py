import unittest
from custom_components.hottub_manager.tariff_plan import Interval,optimize_thermostat
from custom_components.hottub_manager.thermostat_model import Hysteresis,simulate
from custom_components.hottub_manager.thermal import ThermalModel

class ThermostatPlanTests(unittest.TestCase):
    def setUp(self):
        self.model=ThermalModel(.01,2.5,3)
        self.band=Hysteresis(1,-.5)
    def test_actual_setpoint_produces_forecast(self):
        intervals=[Interval(.25,10,.07,True,38.3,None,39)]
        p=optimize_thermostat(self.model,38,intervals,False,self.band)
        self.assertIsNotNone(p)
        self.assertGreaterEqual(p.targets[0],39)
        t,on,minutes=simulate(self.model,38,10,p.targets[0],False,15,self.band)
        self.assertAlmostEqual(t,p.temperatures[0])
        self.assertAlmostEqual(minutes/60,p.heating_hours[0])
        self.assertAlmostEqual(p.cost,minutes/60*3*.07)
    def test_block_requests_only_standby(self):
        p=optimize_thermostat(self.model,38,[Interval(.25,10,.35,False)],True,self.band)
        self.assertEqual(p.targets,(28,))
        self.assertEqual(p.heating_hours,(0,))
    def test_impossible_arrival(self):
        self.assertIsNone(optimize_thermostat(self.model,40,[Interval(.1,10,.07,True,38,None,38.5)],False,self.band))
