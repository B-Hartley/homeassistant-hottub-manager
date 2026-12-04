import unittest
import json
from custom_components.hottub_manager.session_state import State,Booking,apply,encode,decode,effective

class AutoTests(unittest.TestCase):
    def setUp(self):
        self.b=Booking("a",1000,2800,38.5)
        self.args={"enabled":True,"occupied":True,"fresh":True,"blocked":False,"id":"a"}
    def extend(self,s,now,recurring=None,**args):
        return apply(s,"auto_extend",now,recurring or (self.b,),expected_revision=s.revision,**(self.args|args))
    def test_extension(self):
        s=self.extend(State(),2750)
        self.assertEqual(s.bookings[0].end,3100)
        self.assertEqual(s.bookings[0].original_end,2800)
    def test_restart_cap(self):
        s=State()
        for now in range(2750,4550,300):
            s=self.extend(s,now)
            s=decode(json.loads(json.dumps(encode(s))))
        self.assertEqual(s.bookings[0].end,4600)
        with self.assertRaises(ValueError): self.extend(s,4550)
    def test_never_revive(self):
        with self.assertRaises(ValueError): self.extend(State(),2800)
        with self.assertRaises(ValueError): self.extend(State(cancelled=("a",)),2750)
    def test_inhibitions(self):
        for key,value in (("enabled",False),("occupied",False),("fresh",False),("blocked",True),("id","other")):
            with self.assertRaises(ValueError): self.extend(State(),2750,**{key:value})
        with self.assertRaises(ValueError): self.extend(State(paused=True),2750)
    def test_next_booking(self):
        s=self.extend(State(),2750,(self.b,Booking("b",2900,3500,38)))
        self.assertEqual(s.bookings[0].end,2900)
    def test_manual_extension_preserves_cap(self):
        s=apply(State(),"extend",2000,(self.b,),expected_revision=0,minutes=15)
        self.assertEqual(s.bookings[0].original_end,2800)
    def test_finish(self):
        s=apply(State(),"auto_finish",2000,(self.b,),expected_revision=0,enabled=True,confirmed_finish=True,fresh=True,blocked=False,id="a")
        self.assertEqual(effective(s,(self.b,),2000),())
    def test_finish_does_not_cancel_future(self):
        with self.assertRaises(ValueError):
            apply(State(),"auto_finish",900,(self.b,),expected_revision=0,enabled=True,confirmed_finish=True,fresh=True,blocked=False,id="a")
