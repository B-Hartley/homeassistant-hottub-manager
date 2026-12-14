import unittest
from custom_components.hottub_manager.handover_monitor import HandoverMonitor,handover_issue


def inventory(state="off",current=0,reviewed=True,script_clear=True):
    return {"reviewed":reviewed,"valid":True,"writers":[
        {"kind":"automation","state":state,"current":current,
         "clear":state=="off" and current==0},
        {"kind":"script","state":"off","current":0,"clear":script_clear}]}


class HandoverMonitorTests(unittest.TestCase):
    def test_known_legacy_enabled_and_observation_only_is_normal(self):
        self.assertEqual(handover_issue("observation_only",inventory("on")),"clear")
        self.assertEqual(handover_issue("observation_only",inventory(reviewed=False)),"unverified")

    def test_suspended_legacy_and_inactive_manager_need_attention(self):
        for health in ("observation_only","acceptance_required","recovery_required",
                       "unavailable","review_required","draining"):
            self.assertEqual(handover_issue(health,inventory()),"no_owner")
        for health in ("active","grid_paused","releasing"):
            self.assertEqual(handover_issue(health,inventory()),"clear")

    def test_conflict_and_missing_writer_are_not_clear_while_active(self):
        for report in (inventory("on"),inventory("unavailable",None),
                       inventory(current=1),inventory(script_clear=False)):
            self.assertEqual(handover_issue("active",report),"possible_conflict")
        self.assertEqual(handover_issue("unavailable",inventory("unavailable",None)),"ownership_unverified")

    def test_warning_requires_continuous_two_minute_evidence_and_delivery(self):
        m=HandoverMonitor()
        for time in (0,30,60,90,119):
            self.assertIsNone(m.update(time,"acceptance_required",inventory()))
        self.assertEqual(m.update(120,"acceptance_required",inventory()),"no_owner")
        # No delivery acknowledgement: retry without losing the condition.
        self.assertEqual(m.update(150,"acceptance_required",inventory()),"no_owner")
        m.delivered_action("no_owner")
        self.assertIsNone(m.update(180,"acceptance_required",inventory()))
        self.assertEqual(m.update(210,"active",inventory()),"clear")
        m.delivered_action("clear")
        self.assertIsNone(m.update(240,"active",inventory()))

    def test_unverified_evidence_does_not_dismiss_warning_or_extend_grace(self):
        m=HandoverMonitor()
        m.delivered_action("no_owner")
        self.assertIsNone(m.update(0,"observation_only",inventory(reviewed=False)))
        self.assertIsNone(m.update(30,"unavailable",inventory("unavailable",None)))
        self.assertEqual(m.delivered,"no_owner")
        self.assertEqual(m.update(60,"observation_only",inventory("on")),"clear")
        m.delivered_action("clear")
        self.assertIsNone(m.update(90,"active",inventory("on")))
        self.assertIsNone(m.update(150,"active",inventory("on")))
        self.assertIsNone(m.update(180,"active",inventory(reviewed=False)))
        for time in (210,240,270,300):
            self.assertIsNone(m.update(time,"active",inventory("on")))
        self.assertEqual(m.update(330,"active",inventory("on")),"possible_conflict")

    def test_poll_gap_or_clock_reversal_resets_continuity(self):
        m=HandoverMonitor()
        self.assertIsNone(m.update(0,"unavailable",inventory()))
        self.assertIsNone(m.update(1000,"unavailable",inventory()))
        self.assertIsNone(m.update(1060,"unavailable",inventory()))
        self.assertIsNone(m.update(1,"unavailable",inventory()))
        for time in (31,61,91):
            self.assertIsNone(m.update(time,"unavailable",inventory()))
        self.assertEqual(m.update(121,"unavailable",inventory()),"no_owner")

    def test_mixed_unavailable_or_unverified_execution_needs_attention(self):
        mixed=inventory("off")
        mixed["writers"].append({"kind":"automation","state":"on","current":0,"clear":False})
        for report in (mixed,inventory("unavailable",None),inventory("off",None),
                       inventory("off",1)):
            with self.subTest(report=report):
                self.assertEqual(handover_issue("observation_only",report),"ownership_unverified")
                self.assertEqual(handover_issue("active",report),"possible_conflict")

    def test_uncertain_ownership_is_debounced_and_never_clears_a_warning(self):
        m=HandoverMonitor()
        m.delivered_action("no_owner")
        report=inventory("unavailable",None)
        for time in (0,30,60,90):
            self.assertIsNone(m.update(time,"unavailable",report))
            self.assertEqual(m.delivered,"no_owner")
        self.assertEqual(m.update(120,"unavailable",report),"ownership_unverified")
        m.delivered_action("ownership_unverified")
        self.assertIsNone(m.update(150,"unavailable",report))
        self.assertIsNone(m.update(180,"observation_only",inventory(reviewed=False)))
        self.assertEqual(m.delivered,"ownership_unverified")
        self.assertEqual(m.update(210,"observation_only",inventory("on")),"clear")

    def test_unknown_review_and_empty_inventory_are_not_ownership_assessments(self):
        for report in (None,inventory(reviewed=False),{"reviewed":True,"valid":False},
                       {"reviewed":True,"valid":True,"writers":[]}):
            self.assertEqual(handover_issue("unavailable",report),"unverified")
