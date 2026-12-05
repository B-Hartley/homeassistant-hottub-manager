import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.tariff_plan import Interval,optimize

class ComfortTests(unittest.TestCase):
    def test_morning_and_evening(self):
        now=datetime(2026,12,7,23,30,tzinfo=timezone.utc)
        starts=[now+timedelta(hours=6.5),now+timedelta(hours=19.5)]
        sessions=[Occurrence(str(i),t,t+timedelta(minutes=30),38.5) for i,t in enumerate(starts)]
        r=forecast(ThermalModel(.01,2.5,3),37,10,now,sessions,"Europe/London",.07,.35)
        self.assertEqual(r["status"],"advisory")
        checkpoints=[row for row in r["timeline"] if row["end"] in {t.isoformat() for t in starts}]
        self.assertEqual(len(checkpoints),2)
        for row in checkpoints:
            self.assertGreaterEqual(row["temperature"],38.5)
            self.assertLessEqual(row["temperature"],39)
    def test_cannot_cool_in_time(self):
        self.assertIsNone(optimize(ThermalModel(.01,2.5,3),40,[Interval(.1,10,.07,True,38,None,38.5)]))
    def test_reversed_bounds(self):
        with self.assertRaises(ValueError):
            optimize(ThermalModel(.01,2.5,3),38,[Interval(.25,10,.07,True,39,None,38)])
