import unittest
from custom_components.hottub_manager.hysteresis_learning import Observation,learn

class HysteresisLearningTests(unittest.TestCase):
    def observations(self):
        rows=[]
        for cycle in range(3):
            start=cycle*720
            for t in range(0,360,30):
                rows.append(Observation(start+t,38 if t==0 and cycle else 37.5,38,False))
            for t in range(360,720,30):
                rows.append(Observation(start+t,37.5 if t<690 else 38,38,True))
        rows.append(Observation(2160,38,38,False))
        return rows
    def test_stable_transitions(self):
        r=learn(self.observations())
        self.assertEqual(r["hysteresis_start_count"],3)
        self.assertEqual(r["hysteresis_stop_count"],3)
        self.assertEqual(r["hysteresis_start_offset"],.5)
        self.assertEqual(r["hysteresis_stop_offset"],0)
        self.assertEqual(r["hysteresis_status"],"provisional")
    def test_reject_target_change(self):
        rows=[Observation(t,37.5,38,False) for t in range(0,360,30)]
        rows.append(Observation(360,37.5,39,True))
        self.assertEqual(learn(rows)["hysteresis_start_count"],0)
    def test_reject_gap(self):
        rows=[Observation(t,37.5,38,False) for t in range(0,360,30)]
        rows.append(Observation(600,37.5,38,True))
        self.assertEqual(learn(rows)["hysteresis_start_count"],0)
    def test_reject_unknown(self):
        rows=[Observation(t,37.5,38,False) for t in range(0,360,30)]
        rows.extend([None,Observation(360,37.5,38,True)])
        self.assertEqual(learn(rows)["hysteresis_start_count"],0)
    def test_reject_abrupt_jump(self):
        rows=[Observation(t,38.5,38,False) for t in range(0,360,30)]
        rows.append(Observation(360,37.5,38,True))
        self.assertEqual(learn(rows)["hysteresis_start_count"],0)
