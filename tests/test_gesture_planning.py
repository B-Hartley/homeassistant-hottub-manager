import unittest,json
from custom_components.hottub_manager.session_state import State,Booking,apply,encode,decode
from custom_components.hottub_manager.gesture_planning import manual_command,pre_session_pulse
from custom_components.hottub_manager.policy import Context,decide

class GesturePlanningTests(unittest.TestCase):
    def setUp(self):
        self.b=Booking("a",1000,2800,38.5)
    def arm(self,s,now=900):
        return apply(s,"scheduled_pulse",now,(self.b,),expected_revision=s.revision,id="a",commissioned=True,blocked=False,occupied=False)
    def test_persisted_pulse(self):
        s=decode(json.loads(json.dumps(encode(self.arm(State())))))
        self.assertEqual(pre_session_pulse(s,(self.b,),950,occupied=False,blocked=False),38.5)
        self.assertIsNone(pre_session_pulse(s,(self.b,),1000,occupied=False,blocked=False))
    def test_no_replay_after_interrupt(self):
        s=self.arm(State())
        s=apply(s,"interrupt_pulse",930,(self.b,),expected_revision=s.revision,id="a")
        with self.assertRaises(ValueError): self.arm(s,950)
    def test_missed_window(self):
        with self.assertRaises(ValueError): self.arm(State(),1000)
    def test_gesture_finish_not_distant(self):
        self.assertIsNone(manual_command(State(),(self.b,),100,38,34,origin="verified_external"))
    def test_finish_preparing(self):
        cmd,args=manual_command(State(),(self.b,),900,38,34,origin="verified_external",preparing_id="a")
        s=apply(State(),cmd,900,(self.b,),expected_revision=0,**args)
        self.assertEqual(s.cancelled,("a",))
    def test_unknown_origin(self):
        self.assertIsNone(manual_command(State(),(),100,38,40,origin="unknown",new_id="once:x"))
    def test_use_now_no_overlap(self):
        cmd,args=manual_command(State(),(self.b,),400,38,40,origin="verified_external",new_id="once:x")
        self.assertEqual(args["minutes"],10)
    def test_pulse_policy(self):
        self.assertEqual(decide(Context(available=True,planned_target=38.5,pulse=True)).target,40)
        self.assertFalse(decide(Context(available=True,planned_target=38.5,pulse=True)).may_write)
