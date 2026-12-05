import unittest
from datetime import datetime,timezone,timedelta
from dataclasses import replace
from custom_components.hottub_manager.telegram_dispatch import Event,dispatch
from custom_components.hottub_manager.session_state import State,encode,decode

class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,5,10,tzinfo=timezone.utc)
        self.event=Event("bot",-10,12,"42",self.now.timestamp(),"/tub_sched_off")
        self.allowed={("bot",-10,12)}
    def run_event(self,state=State(),event=None,now=None):
        return dispatch(state,(),event or self.event,self.allowed,now or self.now,"Europe/London")
    def test_atomic_receipt(self):
        state,r=self.run_event()
        self.assertTrue(state.paused)
        self.assertEqual(r.status,"accepted")
        state=decode(encode(state))
        again,r=self.run_event(state)
        self.assertEqual(r.status,"duplicate")
        self.assertEqual(again,state)
    def test_sender(self):
        self.assertEqual(self.run_event(event=replace(self.event,sender=13))[1].status,"unauthorized_or_stale")
    def test_chat(self):
        self.assertEqual(self.run_event(event=replace(self.event,chat=-11))[1].status,"unauthorized_or_stale")
    def test_bot(self):
        self.assertEqual(self.run_event(event=replace(self.event,bot="other"))[1].status,"unauthorized_or_stale")
    def test_old(self):
        self.assertEqual(self.run_event(now=self.now+timedelta(seconds=121))[1].status,"unauthorized_or_stale")
    def test_future(self):
        self.assertEqual(self.run_event(event=replace(self.event,timestamp=self.now.timestamp()+1))[1].status,"unauthorized_or_stale")
    def test_booking(self):
        state,r=self.run_event(event=replace(self.event,message="/tub_temp_38.5"))
        self.assertEqual(state.bookings[0].target,38.5)
        self.assertEqual(len(state.telegram_receipts),1)
    def test_read_only(self):
        state,r=self.run_event(event=replace(self.event,message="/tub"))
        self.assertEqual(state,State())
        self.assertEqual(r.status,"read_only")
    def test_maintenance_atomic(self):
        event=replace(self.event,message="/chlorine_added")
        state,r=self.run_event(event=event)
        self.assertEqual(state.chlorine_added_at,event.timestamp)
        self.assertEqual(r.status,"accepted")
        self.assertEqual(self.run_event(decode(encode(state)),event=event)[1].status,"duplicate")
