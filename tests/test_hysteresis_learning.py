import unittest
from custom_components.hottub_manager.hysteresis_learning import Observation,learn,historical_summary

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

    def test_sparse_historical_switching(self):
        rows=[Observation(0,38,38,False),Observation(900,37.5,38,True),
              Observation(1800,38,38,False)]
        self.assertEqual(learn(rows)["hysteresis_start_count"],0)
        result=historical_summary(rows)
        self.assertEqual(result["hysteresis_start_count"],1)
        self.assertEqual(result["hysteresis_stop_count"],1)
    def test_historical_unknown_breaks(self):
        rows=[Observation(0,38,38,False),None,Observation(900,37.5,38,True)]
        self.assertEqual(historical_summary(rows)["hysteresis_start_count"],0)
    def test_historical_long_gap_rejected(self):
        rows=[Observation(0,38,38,False),Observation(1801,37.5,38,True)]
        self.assertEqual(historical_summary(rows)["hysteresis_start_count"],0)
    def test_historical_target_change_rejected(self):
        rows=[Observation(0,38,38,False),Observation(900,38,39,True)]
        self.assertEqual(historical_summary(rows)["hysteresis_start_count"],0)
