import unittest
from custom_components.hottub_manager.source_config import runtime_options

class RuntimeOptionsTests(unittest.TestCase):
    def test_schedule_only(self):
        self.assertEqual(runtime_options({"schedule":{"week":[]},"schedule_revision":1,"outside":"sensor.a"}),
                         runtime_options({"schedule":{"week":[1]},"schedule_revision":2,"outside":"sensor.a"}))
    def test_source_changes(self):
        self.assertNotEqual(runtime_options({"outside":"sensor.a"}),runtime_options({"outside":"sensor.b"}))
    def test_nested_snapshot_is_independent(self):
        options={"activity_bindings":{"people":"binary_sensor.a"}}
        original=runtime_options(options)
        options["activity_bindings"]["people"]="binary_sensor.b"
        self.assertNotEqual(original,runtime_options(options))
