import unittest
from custom_components.hottub_manager.hysteresis_learning import LiveTransitions,Observation,summarize

class LiveTests(unittest.TestCase):
    def stable(self,tracker):
        for t in range(0,360,30):
            self.assertIsNone(tracker.push(Observation(t,37.5,38,False)))
    def test_one_transition_only(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        self.assertEqual(tracker.push(Observation(360,37.5,38,True)),(True,.5))
        self.assertIsNone(tracker.push(Observation(390,37.5,38,True)))
    def test_unknown_resets(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        tracker.push(None)
        self.assertIsNone(tracker.push(Observation(360,37.5,38,True)))
    def test_setpoint_change_rejected(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        self.assertIsNone(tracker.push(Observation(360,37.5,39,True)))
    def test_summary_signed_offsets(self):
        self.assertEqual(summarize([.5,1,.5],[-.5]*3)["hysteresis_stop_offset"],-.5)
    def test_restart_no_transition(self):
        self.assertIsNone(LiveTransitions().push(Observation(360,37.5,38,True)))

    def test_target_change_associated_start(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        self.assertIsNone(tracker.push(Observation(360,37.5,39,False)))
        self.assertIsNone(tracker.push(Observation(390,37.5,39,True)))
        self.assertEqual(tracker.command_transition,"start")
        tracker.push(Observation(420,37.5,39,True))
        self.assertIsNone(tracker.command_transition)
    def test_command_evidence_discarded_on_gap(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        tracker.push(Observation(360,37.5,39,False))
        tracker.push(Observation(600,37.5,39,True))
        self.assertIsNone(tracker.command_transition)
    def test_command_evidence_discarded_on_unknown(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        tracker.push(Observation(360,37.5,39,False))
        tracker.push(None)
        tracker.push(Observation(390,37.5,39,True))
        self.assertIsNone(tracker.command_transition)
    def test_natural_transition_not_command(self):
        tracker=LiveTransitions()
        self.stable(tracker)
        self.assertEqual(tracker.push(Observation(360,37.5,38,True)),(True,.5))
        self.assertIsNone(tracker.command_transition)
