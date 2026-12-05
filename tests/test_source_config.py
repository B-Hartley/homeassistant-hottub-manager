import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.source_config import source_config,preferences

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
