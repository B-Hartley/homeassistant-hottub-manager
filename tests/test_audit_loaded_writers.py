import json
import unittest
from scripts.audit_loaded_writers import audit


class LoadedWriterAuditTests(unittest.TestCase):
    def test_nested_mixed_branches_and_call_chain(self):
        configs={
            "automation.shared":{"actions":[{"choose":[{"conditions":[{"condition":"state","entity_id":"climate.spa"}],
                "sequence":[{"action":"script.bridge"}]}],"default":[{"action":"light.turn_on","target":{"entity_id":"light.other"}}]}]},
            "script.bridge":{"sequence":[{"action":"script.turn_on","target":{"entity_id":"script.writer"}}]},
            "script.writer":{"sequence":[{"service":"climate.set_temperature","data":{"entity_id":"climate.spa","temperature":28}}]},
            "automation.reader":{"trigger":[{"entity_id":"climate.spa"}],"actions":[{"action":"notify.test","data":{"message":"climate.spa PRIVATE TEXT"}}]},
            "automation.other":{"actions":[{"action":"climate.set_temperature","target":{"entity_id":"climate.other"}}]},
        }
        report=audit(configs,["climate.spa"])
        rows={r["entity"]:r for r in report["candidates"]}
        self.assertEqual(set(rows),{"automation.shared","script.bridge","script.writer","automation.reader"})
        self.assertEqual(rows["script.writer"]["direct_targets"],["climate.spa"])
        self.assertEqual(rows["automation.shared"]["candidate_calls"],["script.bridge"])
        self.assertEqual(rows["automation.reader"]["direct_targets"],[])
        self.assertNotIn("PRIVATE TEXT",json.dumps(report))
        self.assertFalse(report["complete_inventory"])

    def test_broad_dynamic_and_unknown_callers(self):
        configs={
            "automation.area":{"action":[{"action":"homeassistant.turn_off","target":{"area_id":"example"}}]},
            "automation.template":{"actions":[{"action":"{{ action_name }}"}]},
            "automation.unresolved":{"actions":[{"action":"script.missing"}]},
            "automation.blueprint":{"use_blueprint":{"path":"private.yaml"}},
            "automation.device":{"actions":[{"device_id":"hidden","type":"turn_off","domain":"switch"}]},
        }
        rows={r["entity"]:r for r in audit(configs,["climate.spa"])["candidates"]}
        self.assertEqual(len(rows),5)
        self.assertEqual(rows["automation.area"]["review_flags"],["broad_or_dynamic_target"])
        self.assertEqual(rows["automation.unresolved"]["unresolved_calls"],["script.missing"])
        self.assertNotIn("private.yaml",json.dumps(rows))
        self.assertNotIn("hidden",json.dumps(rows))

    def test_legacy_helpers_and_repeat(self):
        configs={"script.boost":{"sequence":[{"repeat":{"count":2,"sequence":[
            {"action":"input_boolean.turn_on","target":{"entity_id":"input_boolean.boost"}}]}}]}}
        self.assertEqual(audit(configs,["input_boolean.boost"])["candidates"][0]["direct_targets"],["input_boolean.boost"])

    def test_cyclic_calls_do_not_loop(self):
        configs={"script.a":{"sequence":[{"action":"script.b"}]},
                 "script.b":{"sequence":[{"action":"script.a"},{"action":"climate.set_temperature","target":{"entity_id":"climate.spa"}}]}}
        self.assertEqual(len(audit(configs,["climate.spa"])["candidates"]),2)

    def test_invalid_input_rejected(self):
        for config,targets in (([],["climate.spa"]),({"invalid":{}},["climate.spa"]),({},["not valid"])):
            with self.assertRaises(ValueError):
                audit(config,targets)
