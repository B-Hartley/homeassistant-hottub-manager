import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.source_config import source_config,preferences,outside_temperature

class SourceConfigTests(unittest.TestCase):
    def setUp(self):
        self.data=dict(thermostat="climate.spa",outside="sensor.old",normal_target=38.5,finish_threshold=35.5,net_rate=1.8,learn_from_mode=True)
    def test_legacy(self):
        self.assertEqual(source_config(SimpleNamespace(data=self.data,options={})),self.data)
    def test_override(self):
        e=SimpleNamespace(data=self.data,options={"outside":"sensor.new","learn_from_mode":False,"schedule":{}})
        self.assertEqual(source_config(e)["outside"],"sensor.new")
        self.assertFalse(source_config(e)["learn_from_mode"])
        self.assertNotIn("schedule",source_config(e))
    def test_clear(self):
        self.assertIsNone(source_config(SimpleNamespace(data=self.data,options={"outside":None}))["outside"])
    def test_threshold(self):
        with self.assertRaises(ValueError):
            preferences({**self.data,"finish_threshold":39})
    def test_target_step(self):
        with self.assertRaises(ValueError):
            preferences({**self.data,"normal_target":38.3})

    def test_half_degree_target_is_valid_for_setup_and_options(self):
        self.assertEqual(preferences({**self.data,"normal_target":38.5})["normal_target"],38.5)

    def test_optional_outside_can_be_cleared_without_lookup(self):
        class NoLookup:
            def get(self,entity_id):
                raise AssertionError("Cleared sensor must not be looked up")
        updated=preferences({k:v for k,v in self.data.items() if k!="outside"})
        self.assertIsNone(outside_temperature(NoLookup(),updated["outside"]))

    def test_outside_temperature_source_validates_units_and_values(self):
        class States:
            def __init__(self,state): self.state=state
            def get(self,entity_id):
                self.entity_id=entity_id.lower()  # HA requires a string entity ID.
                return self.state
        for value,unit,expected in (("7.5","°C",7.5),("unknown","°C",None),
                                    ("unavailable","°C",None),("nan","°C",None),
                                    ("45","°F",None)):
            with self.subTest(value=value,unit=unit):
                states=States(SimpleNamespace(state=value,attributes={"unit_of_measurement":unit}))
                self.assertEqual(outside_temperature(states,"sensor.outside"),expected)
        self.assertIsNone(outside_temperature(States(None),"sensor.outside"))
