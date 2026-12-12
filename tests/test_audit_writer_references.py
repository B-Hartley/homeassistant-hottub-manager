import json
from pathlib import Path
import tempfile
import unittest
from scripts.audit_writer_references import scan


class WriterAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def write(self,name,content):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(content,encoding="utf-8")
        return path

    def test_exact_refs_and_no_source_content(self):
        self.write("automations.yaml","action: climate.set_temperature\nentity_id: climate.spa\nmessage: unrelated secret value\nentity_id: climate.spa_other\n")
        self.write("helpers.yaml","entity_id: input_number.legacy_target\n")
        self.write("unrelated.yaml","entity_id: climate.spa_other\n")
        result=scan(self.root,"climate.spa",["input_number.legacy_target"])
        rows={r["file"]:r for r in result["references"]}
        self.assertEqual(set(rows),{"automations.yaml","helpers.yaml"})
        self.assertEqual(rows["automations.yaml"]["entities"]["climate.spa"]["lines"],[2])
        self.assertEqual(rows["automations.yaml"]["climate_action_lines"],[1])
        self.assertNotIn("unrelated secret value",json.dumps(result))
        self.assertFalse(result["complete_inventory"])

    def test_broad_targets_and_dashboard(self):
        self.write("packages/heat.yaml","action: climate.set_temperature\ntarget:\n  area_id: garden\n")
        self.write(".storage/lovelace.hall",'{"entity":"climate.spa"}')
        self.write(".storage/core.config_entries",'{"entity":"climate.spa"}')
        self.write("secrets.yaml","climate.spa")
        rows={r["file"]:r for r in scan(self.root,"climate.spa")["references"]}
        self.assertTrue(rows["packages/heat.yaml"]["possible_broad_target"])
        self.assertIn(".storage/lovelace.hall",rows)
        self.assertNotIn(".storage/core.config_entries",rows)
        self.assertNotIn("secrets.yaml",rows)

    def test_bounds_and_symlink(self):
        self.write("a.yaml","climate.spa")
        self.write("b.yaml","climate.spa")
        result=scan(self.root,"climate.spa",max_files=1)
        self.assertTrue(result["limit_reached"])
        self.assertEqual(result["scanned_files"],1)
        (self.root/"link.yaml").symlink_to(self.root/"a.yaml")
        result=scan(self.root,"climate.spa",max_bytes=2)
        self.assertEqual(result["skipped_files"],3)
        self.assertFalse(result["complete_inventory"])

    def test_invalid_entities_and_limits(self):
        for kwargs in ({"thermostat":"switch.spa"},{"thermostat":"climate.spa","related":["not an entity"]},{"thermostat":"climate.spa","max_files":0}):
            with self.assertRaises(ValueError):
                scan(self.root,**kwargs)

    def test_reference_line_count_is_bounded(self):
        self.write("many.yaml","climate.spa\n"*120)
        row=scan(self.root,"climate.spa")["references"][0]
        self.assertEqual(row["entities"]["climate.spa"]["count"],120)
        self.assertEqual(len(row["entities"]["climate.spa"]["lines"]),100)
