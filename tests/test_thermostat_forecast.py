import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.thermostat_model import Hysteresis,simulate

class ThermostatForecastTests(unittest.TestCase):
    def test_forecast_exposes_simulated_setpoints(self):
        now=datetime(2026,12,8,17,0,tzinfo=timezone.utc)
        model=ThermalModel(.01,2.5,3)
        band=Hysteresis(1,-.5)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        r=forecast(model,37,10,now,[session],"Europe/London",.07,.35,heating=False,band=band)
        self.assertEqual(r["status"],"advisory")
        self.assertEqual(r["method"],"thermostat")
        self.assertEqual(r["target"],r["timeline"][0]["setpoint"])
        water=37
        heating=False
        cost=0
        for row in r["timeline"]:
            a=datetime.fromisoformat(row["start"])
            b=datetime.fromisoformat(row["end"])
            water,heating,minutes=simulate(model,water,10,row["setpoint"],heating,(b-a).total_seconds()/60,band)
            self.assertAlmostEqual(water,row["temperature"],delta=.006)
            self.assertAlmostEqual(minutes,row["heating_minutes"],delta=.006)
            cost+=minutes/60*3*row["price"]
        self.assertAlmostEqual(cost,r["cost"],delta=.000051)
