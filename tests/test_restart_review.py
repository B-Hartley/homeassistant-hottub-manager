import unittest
from custom_components.hottub_manager.restart_review import review_record,matches_review,acknowledged_setpoint


class RestartReviewTests(unittest.TestCase):
    def setUp(self):
        self.actor="admin"
        self.source="a"*64
        self.data={"thermostat":"climate.spa"}
        self.options={"control_strategy":"native","commissioning_writers":["automation.writer"],
            "schedule_revision":1,"schedule":{"week":[]},"secret":"private"}
        self.record=review_record(self.actor,self.source,self.data,self.options)

    def test_schedule_edits_do_not_invalidate_but_configuration_edits_do(self):
        self.assertTrue(matches_review(self.record,self.actor,self.source,self.data,
            self.options|{"schedule_revision":2,"schedule":{"week":[1]}}))
        for options in (self.options|{"control_strategy":"optimized"},
                        self.options|{"commissioning_writers":["automation.other"]},
                        self.options|{"secret":"changed"}):
            self.assertFalse(matches_review(self.record,self.actor,self.source,self.data,options))
        self.assertFalse(matches_review(self.record,self.actor,self.source,
            {"thermostat":"climate.other"},self.options))
        self.assertNotIn("private",str(self.record))

    def test_actor_source_and_version_are_bound(self):
        self.assertFalse(matches_review(self.record,"other",self.source,self.data,self.options))
        self.assertFalse(matches_review(self.record,self.actor,"b"*64,self.data,self.options))
        for record in (None,{},self.record|{"version":2},self.record|{"version":True},
                       self.record|{"extra":"unexpected"}):
            self.assertFalse(matches_review(record,self.actor,self.source,self.data,self.options))

    def test_only_valid_acknowledged_setpoint_can_seed_reacceptance(self):
        record={"source":self.source,"operation":"previous","target":28}
        self.assertTrue(acknowledged_setpoint(record,self.source))
        self.assertTrue(acknowledged_setpoint(record|{"target":38.5},self.source))
        for change in ({"source":"b"*64},{"operation":""},{"target":38.2},{"target":27.5},{"target":40.5},{"target":"28"},{"target":True}):
            self.assertFalse(acknowledged_setpoint(record|change,self.source))

    def test_read_only_ha_config_mappings_match_plain_dict(self):
        from types import MappingProxyType
        self.assertEqual(review_record(self.actor,self.source,MappingProxyType(self.data),MappingProxyType(self.options)),self.record)
