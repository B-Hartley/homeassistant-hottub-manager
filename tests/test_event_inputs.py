import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.event_inputs import read_events,active_down,control_events,Feed
from custom_components.hottub_manager.tariff_windows import tariff_at,Event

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

    def test_advance_margin_exact_boundaries(self):
        start=self.now+timedelta(hours=1)
        end=start+timedelta(hours=1)
        original=Event(start,end,"down",True)
        planned=Feed(control_events((original,)),"fresh")
        self.assertEqual(original.start,start)
        self.assertEqual(planned.events[0].start,start-timedelta(minutes=5))
        self.assertFalse(active_down(planned,start-timedelta(minutes=5,seconds=1)))
        self.assertTrue(active_down(planned,start-timedelta(minutes=5)))
        self.assertFalse(tariff_at(start-timedelta(minutes=5),.07,.35,[],planned.events).allowed)
        self.assertTrue(active_down(planned,end-timedelta(seconds=1)))
        self.assertFalse(active_down(planned,end))

    def test_overlapping_margins_and_discount(self):
        first=Event(self.now,self.now+timedelta(minutes=30),"down",True)
        second=Event(self.now+timedelta(minutes=34),self.now+timedelta(minutes=60),"down",True)
        discount=Event(self.now,self.now+timedelta(hours=2),"up",True,0)
        events=control_events((first,second,discount))
        self.assertEqual(events[2],discount)
        self.assertTrue(active_down(Feed(events,"fresh"),first.end))
        self.assertFalse(tariff_at(first.end,.07,.35,[],events).allowed)
        self.assertTrue(tariff_at(second.end,.07,.35,[],events).allowed)

    def test_unconfirmed_and_zero_margin(self):
        event=Event(self.now,self.now+timedelta(hours=1),"down",False)
        self.assertEqual(control_events((event,)),(event,))
        self.assertFalse(active_down(Feed((event,),"fresh"),self.now))
        confirmed=Event(event.start,event.end,"down",True)
        self.assertEqual(control_events((confirmed,),0),(confirmed,))

    def test_invalid_margin(self):
        for margin in (-1,61,True,2.5):
            with self.assertRaises(ValueError):
                control_events((),margin)

    def test_invalid_or_missing_event_never_qualifies(self):
        from unittest.mock import patch

        self.assertEqual(read_events({}, self.options, self.now).status, "unavailable")
        for obj, changes in (
            (self.attrs, {"events": [self.row] * 101}),
            (self.row, {"confirmed": 1}),
            (self.row, {"end": self.row["start"]}),
            (self.row, {"start": self.now.replace(tzinfo=None)}),
        ):
            with self.subTest(fields=list(changes)), patch.dict(obj, changes):
                self.assertEqual(self.read().status, "invalid")

    def test_invalid_tariff_and_overlays(self):
        with self.assertRaises(ValueError):
            tariff_at(self.now, -.1, .2, [])
        with self.assertRaises(ValueError):
            Event(self.now, self.now, "down")
        with self.assertRaises(ValueError):
            Event(self.now, self.now+timedelta(hours=1), "up", True, -1)
