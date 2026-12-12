import unittest
from custom_components.hottub_manager.switching_candidates import (
    Packet,SwitchingCandidates,Candidate,decode_rows,export_rows,summary)


class SwitchingTests(unittest.TestCase):
    def setUp(self):
        self.c=SwitchingCandidates()

    def push(self,t,heating=False,water=None,target=38,sequence=None):
        return self.c.push(Packet(t,t+1 if sequence is None else sequence,target,heating,water))

    def stable(self,heating=False,water=None):
        for t in range(0,301,30):
            self.assertIsNone(self.push(t,heating,water))

    def test_idle_gap_then_qualified_start_sample(self):
        self.stable()
        self.assertIsNone(self.push(330,True))
        self.assertEqual(self.push(360,True,37.5),(True,Candidate(.5,30,30)))
        self.assertIsNone(self.push(390,True,37.5))
        self.assertIsNone(self.push(390,True,37.5))

    def test_stop_with_immediate_qualified_water(self):
        self.stable(True,38)
        self.assertEqual(self.push(330,False,38.5),(False,Candidate(-.5,30,0)))

    def test_target_changes_break_natural_continuity(self):
        self.stable()
        self.assertIsNone(self.push(330,True,target=39))
        self.assertIsNone(self.push(360,True,38,target=39))
        self.assertIsNone(self.push(390,True,38,target=38))

    def test_unknown_conditions_and_gaps_break_continuity(self):
        self.stable()
        self.assertIsNone(self.c.push(None))
        self.assertIsNone(self.push(330,True,37.5))
        self.c.reset()
        self.stable()
        self.assertIsNone(self.push(420,True,37.5))

    def test_late_sample_and_excessive_transition_span_rejected(self):
        self.stable()
        self.assertIsNone(self.push(330,True))
        self.assertIsNone(self.push(420,True,37.5))
        self.c.reset()
        self.stable()
        self.assertIsNone(self.push(390,True))
        self.assertIsNone(self.push(420,True,37.5))

    def test_duplicate_and_inconsistent_packet_do_not_advance(self):
        self.stable()
        self.assertIsNone(self.push(300))
        self.assertIsNone(self.push(300,True))
        self.assertIsNone(self.push(330,True,37.5))

    def test_short_prior_phase_and_reversal_rejected(self):
        for t in range(0,241,30):
            self.push(t)
        self.assertIsNone(self.push(270,True,37.5))
        self.c.reset()
        self.stable()
        self.push(330,True)
        self.assertIsNone(self.push(360,False,37.5))

    def test_invalid_offset_and_abrupt_sample_rejected(self):
        self.stable()
        self.assertIsNone(self.push(330,True,34))
        self.c.reset()
        self.stable(False,38)
        self.assertIsNone(self.push(330,True,36.5))

    def test_replayed_sequence_breaks_continuity(self):
        self.stable()
        self.assertIsNone(self.push(330,True,37.5,sequence=10))

    def test_storage_validation_and_bounded_summary(self):
        raw={"starts":[{"offset":.5,"interval_seconds":30,"sample_lag_seconds":30}]*101+
             [{"offset":float("nan"),"interval_seconds":30,"sample_lag_seconds":30},
              {"offset":.5,"interval_seconds":90,"sample_lag_seconds":30}],
             "stops":[{"offset":-.5,"interval_seconds":30,"sample_lag_seconds":0}]}
        rows=decode_rows(raw)
        self.assertEqual(len(rows["starts"]),98)
        self.assertEqual(decode_rows(export_rows(rows)),rows)
        s=summary(rows)
        self.assertEqual(s["switch_candidate_start_offset"],.5)
        self.assertEqual(s["switch_candidate_start_span"],60)
        self.assertEqual(s["switch_candidate_stop_lag"],0)
        self.assertIsNone(summary(decode_rows(None))["switch_candidate_start_offset"])
