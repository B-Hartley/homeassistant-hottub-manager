import json
import unittest
from custom_components.hottub_manager.session_state import Booking,State,apply,decode,encode,effective,temporary_flags

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.now=100000
        self.morning=Booking("morning",self.now,self.now+1800,38)
        self.evening=Booking("evening",self.now+36000,self.now+37800,39)
        self.recurring=(self.morning,self.evening)
    def command(self,s,name,**kwargs):
        return apply(s,name,self.now,self.recurring,expected_revision=s.revision,**kwargs)
    def test_cancel_one(self):
        s=self.command(State(),"end")
        self.assertEqual(effective(s,self.recurring,self.now),(self.evening,))
        self.assertEqual(decode(json.loads(json.dumps(encode(s)))),s)
    def test_skip(self):
        s=self.command(State(),"skip_next")
        self.assertEqual(effective(s,self.recurring,self.now),(self.morning,))
    def test_end_while_idle_does_not_cancel_future(self):
        state=State()
        with self.assertRaisesRegex(ValueError,"No matching session"):
            apply(state,"end",self.now-60,self.recurring,expected_revision=0)
        self.assertEqual(effective(state,self.recurring,self.now-60),self.recurring)
    def test_skip_future_preserves_active_temporary_request(self):
        for command,field in (("boost","boost"),("use_now","pulse")):
            with self.subTest(command=command):
                if command=="use_now":
                    state=apply(State(),command,self.now,(self.evening,),expected_revision=0,
                                id="once:current",target=38)
                    recurring=(self.evening,)
                else:
                    state=self.command(State(),command)
                    recurring=self.recurring
                skipped=apply(state,"skip_next",self.now,recurring,expected_revision=state.revision)
                self.assertEqual(getattr(skipped,field+"_id"),getattr(state,field+"_id"))
                self.assertEqual(getattr(skipped,field+"_until"),getattr(state,field+"_until"))
                self.assertIn(self.evening.id,skipped.cancelled)
    def test_end_clears_own_temporary_request(self):
        state=self.command(State(),"boost")
        ended=self.command(state,"end")
        self.assertIsNone(ended.boost_id)
        self.assertIsNone(ended.boost_until)
    def test_stale(self):
        with self.assertRaises(ValueError):
            apply(State(revision=2),"pause",self.now,expected_revision=1)
    def test_extend(self):
        s=self.command(State(),"extend")
        self.assertEqual(effective(s,self.recurring,self.now)[0].end,self.morning.end+900)
    def test_overlap(self):
        with self.assertRaises(ValueError):
            self.command(State(),"use_now",id="extra",target=38)
    def test_use_now_pulse(self):
        s=apply(State(),"use_now",self.now,expected_revision=0,id="extra",target=38)
        b=s.bookings[0]
        self.assertEqual(temporary_flags(s,b,self.now),(True,False))
        self.assertEqual(temporary_flags(s,b,self.now,occupied=True),(False,False))
        self.assertEqual(temporary_flags(s,b,self.now+120),(False,False))
    def test_boost_expiry_and_block(self):
        s=self.command(State(),"boost")
        self.assertEqual(temporary_flags(s,self.morning,self.now),(False,True))
        self.assertEqual(temporary_flags(s,self.morning,self.now,blocked=True),(False,False))
        self.assertEqual(temporary_flags(s,self.morning,self.now+1800),(False,False))
    def test_pause(self):
        s=self.command(self.command(State(),"boost"),"pause")
        self.assertTrue(s.paused)
        self.assertIsNone(s.boost_until)
        self.assertFalse(self.command(s,"resume").paused)
    def test_ready_by(self):
        s=self.command(State(),"ready_by",id="extra",start=self.now+7200,target=38)
        self.assertEqual(len(effective(s,self.recurring,self.now)),3)
    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            self.command(State(),"ready_by",id="extra",start=self.now+7200,target=41)
