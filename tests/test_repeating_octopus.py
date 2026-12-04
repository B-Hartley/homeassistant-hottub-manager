import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.octopus_rates import repeating_rates,price_at

class RepeatingTests(unittest.TestCase):
    def setUp(self):
        self.begin=datetime(2026,1,1,tzinfo=timezone.utc)
        self.now=self.begin+timedelta(hours=12)
        self.key="event.octopus_energy_electricity_example_current_day_rates"
        self.options={"octopus_today_rates":self.key}
        self.rows=[]
        for i in range(48):
            start=self.begin+timedelta(minutes=30*i)
            self.rows.append({"start":start.isoformat(),"end":(start+timedelta(minutes=30)).isoformat(),
                              "value_inc_vat":.08 if i<11 or i==47 or i==15 else .30,
                              "is_intelligent_adjusted":i==15})
        self.states={self.key:SimpleNamespace(state=self.now.isoformat(),attributes={
            "event_type":"octopus_energy_electricity_current_day_rates","mpan":"example","serial_number":"example",
            "tariff_code":"example","rates":self.rows})}
    def read(self): return repeating_rates(self.states,self.options,self.now,"Europe/London")
    def test_projection(self):
        rows,status,cheap,standard=self.read()
        self.assertEqual((status,cheap,standard),("native_repeating_projected",.08,.30))
        self.assertEqual(len(rows),96)
        self.assertEqual(price_at(rows,self.begin+timedelta(hours=7,minutes=30)),.08)
        self.assertEqual(price_at(rows,self.begin+timedelta(days=1,hours=7,minutes=30)),.30)
        self.assertTrue(rows[-1].projected)
    def test_missing(self):
        self.rows.pop(20)
        self.assertEqual(self.read()[1],"native_unavailable")
    def test_unmarked_discount(self):
        self.rows[15]["is_intelligent_adjusted"]=False
        self.assertEqual(self.read()[1],"native_unavailable")
    def test_export(self):
        self.states[self.key].attributes["is_export"]=True
        self.assertEqual(self.read()[1],"native_unavailable")
    def test_stale_day(self):
        self.now+=timedelta(days=1)
        self.assertEqual(self.read()[1],"native_unavailable")
