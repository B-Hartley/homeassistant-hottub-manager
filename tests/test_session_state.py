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

    def test_move_next_preserves_duration_target_and_following_occurrence(self):
        following=Booking("later",self.evening.end+3600,self.evening.end+5400,38)
        recurring=(*self.recurring,following)
        moved=apply(State(),"move_next",self.now,recurring,expected_revision=0,
                    id=self.evening.id,start=self.evening.start-3600)
        updated=Booking(self.evening.id,self.evening.start-3600,self.evening.end-3600,39)
        self.assertEqual(effective(moved,recurring,self.now),(self.morning,updated,following))
        self.assertEqual(moved.bookings,(updated,))
        self.assertEqual(moved.cancelled,())
        self.assertEqual(decode(json.loads(json.dumps(encode(moved)))),moved)
        again=apply(moved,"move_next",self.now,recurring,expected_revision=1,
                    id=self.evening.id,start=self.evening.start-1800)
        self.assertEqual(len(again.bookings),1)
        self.assertEqual(effective(again,recurring,self.now)[1].start,self.evening.start-1800)

    def test_move_next_rejects_past_overlap_stale_identity_and_paused(self):
        following=Booking("later",self.evening.end+3600,self.evening.end+5400,38)
        recurring=(*self.recurring,following)
        for state,ident,start in ((State(),self.evening.id,self.now),
             (State(),self.evening.id,self.now+600),
             (State(),self.evening.id,following.start),
             (State(),following.id,self.evening.start),
             (State(paused=True),self.evening.id,self.evening.start),
             (State(scheduled_pulse_consumed=(self.evening.id,)),self.evening.id,self.evening.start)):
            with self.subTest(state=state,ident=ident,start=start),self.assertRaises(ValueError):
                apply(state,"move_next",self.now,recurring,expected_revision=state.revision,
                      id=ident,start=start)

    def test_move_next_works_for_existing_oneoff(self):
        state=self.command(State(),"ready_by",id="once:next",start=self.now+7200,target=38)
        moved=self.command(state,"move_next",id="once:next",start=self.now+9000)
        self.assertEqual(moved.bookings,(Booking("once:next",self.now+9000,self.now+10800,38),))
