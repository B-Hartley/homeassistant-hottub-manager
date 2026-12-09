import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.tariff_windows import Event

class SessionForecastTests(unittest.TestCase):
    def test_forecast_covers_end(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        start=now+timedelta(hours=1)
        end=start+timedelta(minutes=30)
        s=Occurrence("a",start,end,38.5)
        r=forecast(ThermalModel(.01,2.5,3),38,10,now,[s],"Europe/London",.07,.35)
        self.assertEqual(r["status"],"advisory")
        self.assertEqual(r["timeline"][-1]["end"],end.isoformat())
        self.assertGreaterEqual(r["timeline"][-1]["temperature"],38)
        self.assertLessEqual(r["timeline"][-1]["temperature"],39)
    def test_active_forecast_and_power_down(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        end=now+timedelta(minutes=30)
        s=Occurrence("a",now-timedelta(minutes=5),end,38.5)
        r=forecast(ThermalModel(.01,2.5,3),38.5,10,now,[s],"Europe/London",.07,.35,
                   [Event(now,end,"down",True)])
        self.assertEqual(r["status"],"active_session")
        self.assertEqual(r["target"],38.5)
        self.assertEqual(r["timeline"][-1]["end"],end.isoformat())
        self.assertTrue(all(row["heating_minutes"]==0 for row in r["timeline"]))
    def test_active_unreachable_preserves_target(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        s=Occurrence("a",now,now+timedelta(minutes=30),38.5)
        r=forecast(ThermalModel(.01,2.5,3),30,10,now,[s],"Europe/London",.07,.35)
        self.assertEqual(r["status"],"active_session")
        self.assertEqual(r["target"],38.5)
        self.assertEqual(r["maintenance_forecast"],"infeasible")

    def test_partial_first_interval_not_needed_to_hit_exact_checkpoint(self):
        from custom_components.hottub_manager.tariff_plan import Interval,optimize
        model=ThermalModel(.01,2.5,3)
        water=37
        first=Interval(.07,10,.35)
        second=Interval(.25,10,.35)
        cold=model.temperature(water,10,.32)
        target=model.temperature(cold,10,0) + .2
        plan=optimize(model,water,[first,Interval(second.hours,10,.35,required_end=target)])
        self.assertIsNotNone(plan)
        self.assertAlmostEqual(plan.heating_hours[0],0)
        self.assertGreaterEqual(plan.temperatures[-1],target-1e-8)
        self.assertLess(plan.temperatures[-1]-target,.00001)
