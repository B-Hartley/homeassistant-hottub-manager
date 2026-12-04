import unittest
from custom_components.hottub_manager.learning import Episode,estimate,diagnostics

class CalibrationDiagnosticsTests(unittest.TestCase):
    def test_explains_zero_counts(self):
        episodes=[Episode(36,37,10,1,True,"closed"),
                  Episode(37,37,10,4,False,"closed"),
                  Episode(37,36,10,1,False,"open_no_jets")]
        result=diagnostics(episodes)
        self.assertEqual(result["episode_profiles"],{"closed":2,"open_no_jets":1})
        self.assertEqual(result["heating_candidates_before_loss_fit"],1)
        self.assertEqual(result["episode_classification"]["different_profile"],1)
        self.assertEqual(result["episode_classification"]["cooling_change_too_small_or_wrong_direction"],1)
        self.assertEqual(estimate(episodes)["heating_count"],0)
    def test_cooling_candidate_matches_fit(self):
        episodes=[Episode(38,37,10,4,False,"closed")]*3
        self.assertEqual(diagnostics(episodes)["episode_classification"]["cooling_candidate"],3)
        self.assertEqual(estimate(episodes)["cooling_count"],3)
    def test_empty(self):
        self.assertEqual(diagnostics([])["heating_candidates_before_loss_fit"],0)
