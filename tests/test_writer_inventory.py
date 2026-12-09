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
