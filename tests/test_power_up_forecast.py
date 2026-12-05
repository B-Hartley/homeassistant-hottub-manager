import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.tariff_windows import Event

class PowerUpForecastTests(unittest.TestCase):
    def test_unpriced_never_increases_gross_cost(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        start=now+timedelta(hours=2)
        s=Occurrence("a",start,start+timedelta(minutes=30),38.5)
        args=(ThermalModel(.01,2.5,3),37,10,now,[s],"Europe/London",.07,.35)
        normal=forecast(*args)
        event=Event(now,now+timedelta(hours=1),"up",True)
        result=forecast(*args,[event])
        self.assertEqual(result["status"],"advisory")
        self.assertLessEqual(result["cost"],normal["cost"]+1e-8)
        self.assertTrue(any(row["power_up_opportunity"] for row in result["timeline"]))
        self.assertTrue(all(row["price"]==.35 for row in result["timeline"]))
        self.assertAlmostEqual(result["cost"],sum(row["heating_minutes"]/60*3*row["price"]
                                                for row in result["timeline"]),places=3)
    def test_no_booking_no_comfort_preheat(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        event=Event(now,now+timedelta(hours=1),"up",True)
        result=forecast(ThermalModel(.01,2.5,3),37,10,now,[],"Europe/London",.07,.35,[event])
        self.assertEqual(result["status"],"no_booking")
        self.assertEqual(result["target"],28)
    def test_power_down_takes_precedence(self):
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        start=now+timedelta(hours=2)
        s=Occurrence("a",start,start+timedelta(minutes=30),38)
        end=now+timedelta(minutes=30)
        r=forecast(ThermalModel(.01,2.5,3),37,10,now,[s],"Europe/London",.07,.35,
                   [Event(now,end,"up",True),Event(now,end,"down",True)])
        self.assertEqual(r["status"],"advisory")
        self.assertFalse(any(row["power_up_opportunity"] for row in r["timeline"]))
