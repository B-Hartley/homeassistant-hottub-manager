import unittest
from custom_components.hottub_manager.tariff_plan import Interval,optimize_thermostat
from custom_components.hottub_manager.thermostat_model import Hysteresis,simulate
from custom_components.hottub_manager.thermal import ThermalModel
from dataclasses import replace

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

    def test_warmer_trajectory_in_same_bucket_can_be_essential(self):
        model=ThermalModel(.01,3,3)
        intervals=[Interval(.05,8,.4),Interval(.125,8,.4),
                   Interval(.25,8,.4,True,38.5,None,39)]
        p=optimize_thermostat(model,37.5,intervals,False,self.band)
        self.assertIsNotNone(p)
        water=37.5
        heating=False
        for interval,target,predicted in zip(intervals,p.targets,p.temperatures):
            water,heating,_=simulate(model,water,8,target,heating,
                                      interval.hours*60,self.band)
            self.assertAlmostEqual(water,predicted)
        self.assertGreaterEqual(water,38.5)
        self.assertLessEqual(water,39)

    def test_active_comfort_rejects_mid_interval_overshoot(self):
        model=ThermalModel(.01,3,3)
        interval=Interval(.25,8,.4,True,38,None,39,fixed_target=38.5)
        # The simulated heater can cross39 C and coast back below it
        # before the end. An endpoint-only check misses that overshoot.
        end,_,_=simulate(model,38.99,8,38.5,True,15,self.band)
        self.assertLess(end,39)
        self.assertIsNotNone(optimize_thermostat(model,38.99,[interval],True,self.band))
        self.assertIsNone(optimize_thermostat(model,38.99,
            [replace(interval,minimum_during=38,maximum_during=39)],True,self.band))

    def test_fixed_target_contract_rejects_unsupported_increment(self):
        with self.assertRaises(ValueError):
            optimize_thermostat(self.model,38,
                [Interval(.25,10,.4,fixed_target=38.3)],False,self.band)
