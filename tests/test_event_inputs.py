import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.event_inputs import read_events,active_down
from custom_components.hottub_manager.tariff_windows import tariff_at

class EventTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,4,12,tzinfo=timezone.utc)
        self.options={"event_feed_entity":"sensor.events","currency":"GBP"}
        self.row={"start":self.now.isoformat(),"end":(self.now+timedelta(hours=1)).isoformat(),"kind":"up","confirmed":True,"price":0,"currency":"GBP"}
        self.attrs={"source_updated_at":self.now.isoformat(),"valid_until":(self.now+timedelta(hours=2)).isoformat(),"events":[self.row]}
    def read(self):
        return read_events({"sensor.events":SimpleNamespace(state="ok",attributes=self.attrs)},self.options,self.now)
    def test_free(self):
        f=self.read()
        self.assertEqual(f.status,"fresh")
        self.assertEqual(tariff_at(self.now,.07,.35,[],f.events).price,0)
    def test_unconfirmed(self):
        self.row["confirmed"]=False
        self.assertEqual(self.read().events,())
    def test_missing_price(self):
        del self.row["price"]
        self.assertEqual(self.read().status,"invalid")
    def test_expired_feed(self):
        self.attrs["valid_until"]=self.now.isoformat()
        self.assertEqual(self.read().status,"stale")
    def test_down_overrides(self):
        self.attrs["events"].append(dict(self.row,kind="down"))
        f=self.read()
        self.assertTrue(active_down(f,self.now))
        self.assertFalse(tariff_at(self.now,.07,.35,[],f.events).allowed)
    def test_currency(self):
        self.row["currency"]="EUR"
        self.assertEqual(self.read().status,"invalid")
    def test_overnight_no_booking(self):
        self.now=self.now.replace(hour=0)
        self.row.update(start=self.now.isoformat(),end=(self.now+timedelta(hours=1)).isoformat())
        self.attrs.update(source_updated_at=self.now.isoformat(),valid_until=(self.now+timedelta(hours=2)).isoformat())
        self.assertFalse(tariff_at(self.now,.07,.35,[],self.read().events).preheat_eligible)
