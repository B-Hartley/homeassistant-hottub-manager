import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.octopus_rates import read_octopus,price_at

class OctopusTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,1,1,12,tzinfo=timezone.utc)
        self.options={"octopus_current_rate":"current","octopus_today_rates":"today","octopus_tomorrow_rates":"tomorrow"}
        identity={"mpan":"example","serial_number":"example"}
        self.states={"current":SimpleNamespace(state=".3",attributes={**identity,"is_export":False,"unit_of_measurement":"GBP/kWh","tariff":"test"}),
                     "today":SimpleNamespace(state=self.now.isoformat(),attributes={**identity,"tariff_code":"test","rates":[{"start":self.now.isoformat(),"end":(self.now+timedelta(minutes=30)).isoformat(),"value_inc_vat":.3}]})}
    def test_import(self):
        rows,status=read_octopus(self.states,self.options,self.now)
        self.assertEqual(status,"native")
        self.assertEqual(price_at(rows,self.now),.3)
        self.assertIsNone(price_at(rows,self.now+timedelta(hours=1)))
    def test_export(self):
        self.states["current"].attributes["is_export"]=True
        self.assertEqual(read_octopus(self.states,self.options,self.now)[1],"native_unavailable")
    def test_mismatch(self):
        self.states["today"].attributes["mpan"]="other"
        self.assertEqual(read_octopus(self.states,self.options,self.now)[1],"native_unavailable")
    def test_price_mismatch(self):
        self.states["current"].state=".4"
        self.assertEqual(read_octopus(self.states,self.options,self.now)[1],"native_unavailable")
    def test_unconfigured(self):
        self.assertEqual(read_octopus({}, {},self.now),((),"not_configured"))

    def test_untrusted_tariff_cannot_supply_partial_prices(self):
        from unittest.mock import patch

        current, today = self.states["current"], self.states["today"]
        row = today.attributes["rates"][0]
        for obj, changes in (
            (self.options, {"currency": "EUR"}),
            (current.attributes, {"mpan": None}),
            (today.attributes, {"tariff_code": "other"}),
            (today.attributes, {"rates": None}),
            (today.attributes, {"rates": [row, dict(row, value_inc_vat=.4)]}),
            (today.attributes, {"rates": [row, dict(row, start=self.now+timedelta(minutes=1))]}),
            (row, {"start": self.now.replace(tzinfo=None)}),
            (row, {"end": self.now}),
        ):
            with self.subTest(changes=changes), patch.dict(obj, changes):
                self.assertEqual(read_octopus(self.states, self.options, self.now), ((), "native_unavailable"))
        for obj, value in ((current, "unknown"), (today, self.now-timedelta(days=3))):
            with patch.object(obj, "state", value):
                self.assertEqual(read_octopus(self.states, self.options, self.now), ((), "native_unavailable"))
