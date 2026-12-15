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

    def test_edit_one_off_retains_identity_and_checks_overlap(self):
        state=self.command(State(),"ready_by",id="once:extra",start=self.now+7200,target=38)
        edited=self.command(state,"edit_booking",id="once:extra",start=self.now+9000,minutes=45,target=39.5)
        self.assertEqual(edited.bookings,(Booking("once:extra",self.now+9000,self.now+11700,39.5),))
        self.assertEqual(edited.revision,state.revision+1)
        self.assertEqual(state.bookings[0].target,38)
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            self.command(edited,"edit_booking",id="once:extra",start=self.evening.start,minutes=30,target=38)
        for kwargs in ({"start":self.now},{"target":38.2},{"minutes":4},{"start":self.now+15*86400}):
            args={"id":"once:extra","start":self.now+9000,"minutes":30,"target":38}|kwargs
            with self.assertRaises(ValueError):
                self.command(edited,"edit_booking",**args)

    def test_named_cancel_and_restore_preserve_active_boost(self):
        state=self.command(State(),"boost")
        state=self.command(state,"ready_by",id="once:extra",start=self.now+7200,target=38)
        cancelled=self.command(state,"cancel_booking",id="once:extra")
        self.assertEqual(cancelled.restorable,(("once:extra",self.now+7200),))
        self.assertEqual(cancelled.boost_id,self.morning.id)
        self.assertEqual(len(effective(cancelled,self.recurring,self.now)),2)
        restored=self.command(decode(json.loads(json.dumps(encode(cancelled)))),"restore_booking",id="once:extra")
        self.assertEqual(restored.cancelled,())
        self.assertEqual(restored.restorable,())
        self.assertEqual(restored.boost_id,self.morning.id)
        self.assertEqual(len(effective(restored,self.recurring,self.now)),3)

    def test_skip_can_restore_only_same_future_occurrence(self):
        skipped=self.command(State(),"skip_next")
        self.assertEqual(skipped.restorable,((self.evening.id,self.evening.start),))
        self.assertEqual(self.command(skipped,"restore_booking",id=self.evening.id).cancelled,())
        changed=Booking(self.evening.id,self.evening.start+3600,self.evening.end+3600,39)
        with self.assertRaises(ValueError):
            apply(skipped,"restore_booking",self.now,(changed,),expected_revision=skipped.revision,id=changed.id)
        with self.assertRaises(ValueError):
            apply(skipped,"restore_booking",self.evening.start,self.recurring,expected_revision=skipped.revision,id=self.evening.id)
        ended=self.command(State(),"end")
        with self.assertRaises(ValueError):
            self.command(ended,"restore_booking",id=self.morning.id)
        # Old storage lacks proof that a cancellation was a future skip.
        old=decode({"cancelled":[self.evening.id]})
        with self.assertRaises(ValueError):
            self.command(old,"restore_booking",id=self.evening.id)

    def test_restore_refuses_overlap_and_paused_planner(self):
        skipped=self.command(State(),"skip_next")
        replacement=self.command(skipped,"ready_by",id="once:replacement",start=self.evening.start,target=38)
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            self.command(replacement,"restore_booking",id=self.evening.id)
        paused=self.command(skipped,"pause")
        with self.assertRaises(ValueError):
            self.command(paused,"restore_booking",id=self.evening.id)

    def test_active_or_pulse_owned_oneoff_not_editable_or_cancellable_as_future(self):
        active=apply(State(),"use_now",self.now,expected_revision=0,id="once:active",target=38)
        for command in ("cancel_booking","edit_booking"):
            with self.assertRaises(ValueError):
                apply(active,command,self.now,expected_revision=active.revision,id="once:active",
                      start=self.now+600,minutes=30,target=38)
        future=Booking("once:future",self.now+60,self.now+1860,38)
        owned=State(bookings=(future,),pulse_id=future.id,pulse_until=future.start)
        with self.assertRaises(ValueError):
            apply(owned,"edit_booking",self.now,expected_revision=0,id=future.id,
                  start=self.now+600,minutes=30,target=38)

    def test_invalid_restorable_storage_rejected(self):
        for raw in ({"restorable":[["missing",self.now]]},
                    {"cancelled":["x"],"restorable":[["x",self.now],["x",self.now]]},
                    {"cancelled":["x"],"restorable":[["x",True]]}):
            with self.assertRaises(ValueError):
                decode(raw)

    def test_named_actions_cannot_select_a_successor_after_clock_advance(self):
        future=Booking("later",self.evening.end+3600,self.evening.end+5400,38)
        state=State()
        for command in ("end","extend","boost"):
            with self.subTest(command=command),self.assertRaisesRegex(ValueError,"Displayed booking"):
                apply(state,command,self.evening.start+60,(self.morning,self.evening,future),
                      expected_revision=0,id=self.morning.id)
        with self.assertRaisesRegex(ValueError,"Displayed booking"):
            apply(state,"skip_next",self.evening.start+60,(self.morning,self.evening,future),
                  expected_revision=0,id=self.evening.id)
        ended=self.command(state,"end",id=self.morning.id)
        self.assertEqual(ended.cancelled,(self.morning.id,))
        skipped=self.command(state,"skip_next",id=self.evening.id)
        self.assertEqual(skipped.cancelled,(self.evening.id,))

    def test_invalid_recovered_records_cannot_grant_a_session(self):
        row = encode(State(bookings=(self.morning,)))["bookings"][0]
        for raw in (
            {"bookings": [row, row]}, {"bookings": [{**row, "id": ""}]},
            {"bookings": [{**row, "original_end": 0}]},
            {"revision": True}, {"cancelled": ["x", "x"]},
            {"scheduled_pulse_consumed": ["x", "x"]}, {"telegram_receipts": [["x", 5]]},
            {"pulse_id": "missing_deadline"}, {"chlorine_added_at": -1},
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode(raw)

    def test_invalid_actions_leave_state_unchanged(self):
        for name, args in (
            ("extend", {"minutes": 61}), ("use_now", {"id": "morning"}),
            ("ready_by", {"id": "late", "start": self.now-1}),
            ("use_now", {"id": "test", "target": 37.25}),
            ("interrupt_pulse", {}), ("gesture_finish", {"verified": False}),
            ("unknown", {}),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.command(State(), name, **args)
        for name in ("extend", "use_now"):
            with self.assertRaises(ValueError):
                self.command(State(paused=True), name)
