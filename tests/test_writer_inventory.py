import unittest
from custom_components.hottub_manager.writer_inventory import inventory_options,valid_inventory

class InventoryTests(unittest.TestCase):
    def test_empty_unreviewed_allowed(self):
        self.assertEqual(inventory_options([],False),{"commissioning_writers":[],"commissioning_inventory_reviewed":False})
    def test_review_requires_automation(self):
        for entities in ([],["script.writer"]):
            with self.assertRaises(ValueError):
                inventory_options(entities,True)
    def test_normalized_inventory(self):
        self.assertEqual(inventory_options(["script.writer","automation.writer"],True)["commissioning_writers"],
                         ["automation.writer","script.writer"])
    def test_duplicate_and_invalid_domain_or_entity(self):
        for entities in (["automation.a","automation.a"],["climate.spa"],["automation."],["automation.a b"],["script.a",42]):
            self.assertFalse(valid_inventory(entities))
            with self.assertRaises(ValueError):
                inventory_options(entities,False)
    def test_review_must_be_boolean(self):
        with self.assertRaises(ValueError):
            inventory_options(["automation.writer"],1)
    def test_bounded_inventory(self):
        self.assertFalse(valid_inventory(["automation.a"+str(i) for i in range(101)]))

    def test_writer_report_keeps_review_and_execution_separate(self):
        from types import SimpleNamespace
        from custom_components.hottub_manager.writer_inventory import writer_report
        options={"commissioning_writers":["script.writer","automation.writer"],
                 "commissioning_inventory_reviewed":True}
        states={"automation.writer":SimpleNamespace(state="off",attributes={"current":0}),
                "script.writer":SimpleNamespace(state="on",attributes={"current":1})}
        report=writer_report(states,options)
        self.assertTrue(report["reviewed"])
        self.assertTrue(report["valid"])
        self.assertTrue(report["writers"][0]["clear"])
        self.assertFalse(report["writers"][1]["clear"])
        self.assertEqual(report["blockers"],["script.writer: enabled or running"])
        states["script.writer"].state="off"
        states["script.writer"].attributes["current"]=False
        self.assertIsNone(writer_report(states,options)["writers"][1]["current"])
        states["script.writer"].attributes["current"]=0
        self.assertEqual(writer_report(states,options)["blockers"],[])
        options["commissioning_inventory_reviewed"]=False
        self.assertEqual(writer_report(states,options)["blockers"],["Writer inventory not reviewed"])

    def test_writer_report_never_accepts_missing_or_invalid_inventory(self):
        from custom_components.hottub_manager.writer_inventory import writer_report
        report=writer_report({},{"commissioning_inventory_reviewed":True,
                                 "commissioning_writers":["automation.missing"]})
        self.assertEqual(report["writers"][0]["state"],"unavailable")
        self.assertFalse(report["writers"][0]["clear"])
        self.assertEqual(report["blockers"],["automation.missing: unavailable"])
        report=writer_report({},{"commissioning_inventory_reviewed":True,
                                 "commissioning_writers":["climate.spa"]})
        self.assertFalse(report["valid"])
        self.assertEqual(report["writers"],[])
