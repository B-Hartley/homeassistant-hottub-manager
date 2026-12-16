import unittest
from custom_components.hottub_manager.control_health import control_health


class ControlHealthTests(unittest.TestCase):
    def status(self,state="disarmed",enabled=False,running=False,armed=False,**kw):
        return {"state":state,"automatic_controller":{"enabled":enabled,
            "running":running,"armed":armed},**kw}

    def test_observation_and_restart_are_distinct(self):
        self.assertEqual(control_health(self.status())[0],"observation_only")
        state,attrs=control_health(self.status(enabled=True,
            last_acknowledged_command={"target":38.5,"source":"private","operation":"private"}))
        self.assertEqual(state,"acceptance_required")
        self.assertTrue(attrs["attention_required"])
        self.assertEqual(attrs["last_confirmed_target"],38.5)
        self.assertTrue(attrs["last_confirmed_target_is_history"])
        self.assertNotIn("source",attrs)
        self.assertNotIn("operation",attrs)

    def test_schedule_wait_reason_is_visible(self):
        status = self.status("schedule_waiting", enabled=True)
        status["automatic_controller"]["last_outcome"] = "safety_checks: grid_clear"
        state, attrs = control_health(status)
        self.assertEqual(state, "schedule_waiting")
        self.assertEqual(attrs["waiting_reason"], "safety_checks: grid_clear")
        self.assertFalse(attrs["scheduler_running"])

    def test_wait_has_no_write_authority(self):
        state, attrs = control_health(self.status("waiting_for_power_down", enabled=True))
        self.assertEqual(state, "waiting_for_power_down")
        self.assertFalse(attrs["scheduler_running"])

    def test_confirmed_grid_pause_is_not_a_disarm(self):
        for state,expected in (("automatic_armed","active"),("automatic_grid_paused","grid_paused")):
            health,attrs=control_health(self.status(state,True,True,True))
            self.assertEqual(health,expected)
            self.assertFalse(attrs["attention_required"])

    def test_recovery_and_uncertainty_take_precedence(self):
        for status in (self.status("recovery_required"),self.status("journal_unavailable"),
                       self.status("automatic_armed",True,True,True,
                           automatic_demand={"state":"uncertain"})):
            health,attrs=control_health(status)
            self.assertEqual(health,"recovery_required")
            self.assertTrue(attrs["attention_required"])

    def test_retained_demand_requires_review_even_after_disabling(self):
        health,attrs=control_health(self.status(automatic_demand={"review_required":True}))
        self.assertEqual(health,"review_required")
        self.assertTrue(attrs["attention_required"])

    def test_inconsistent_status_never_claims_active_or_paused(self):
        for state in ("automatic_armed","automatic_grid_paused","closed","unexpected"):
            health,attrs=control_health(self.status(state,True,False,True))
            self.assertEqual(health,"unavailable")
            self.assertTrue(attrs["attention_required"])

    def test_release_and_draining_are_distinct(self):
        for state,expected in (("automatic_releasing","releasing"),("automatic_draining","draining")):
            self.assertEqual(control_health(self.status(state,True,True))[0],expected)

    def test_invalid_history_never_becomes_target(self):
        for value in (True,float("nan"),"38.5",41):
            _,attrs=control_health(self.status(last_acknowledged_command={"target":value}))
            self.assertIsNone(attrs["last_confirmed_target"])

    def test_manual_hold_and_source_pause_keep_scheduler_visible(self):
        for state in ("source_paused", "manual_hold"):
            health, attrs = control_health(self.status("automatic_" + state, True, True, True))
            self.assertEqual(health, state)
            self.assertTrue(attrs["scheduler_running"])
            self.assertFalse(attrs["attention_required"])
