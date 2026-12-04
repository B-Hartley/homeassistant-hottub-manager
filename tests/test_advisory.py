import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel

class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,7,23,30,tzinfo=timezone.utc)
        self.model=ThermalModel(.01,2.5,3)
    def test_no_booking(self):
        self.assertEqual(forecast(self.model,37,10,self.now,[],"Europe/London",.07,.35)["status"],"no_booking")
    def test_active(self):
        s=Occurrence("a",self.now-timedelta(minutes=10),self.now+timedelta(minutes=20),38)
        self.assertEqual(forecast(self.model,37,10,self.now,[s],"Europe/London",.07,.35)["target"],38)
    def test_future(self):
        s=Occurrence("a",self.now+timedelta(hours=2),self.now+timedelta(hours=2.5),38)
        r=forecast(self.model,37,10,self.now,[s],"Europe/London",.07,.35)
        self.assertEqual(r["status"],"advisory")
        self.assertGreater(r["cost"],0)
        self.assertIsNotNone(r["heat_start"])
        self.assertIsNone(r["target"])
