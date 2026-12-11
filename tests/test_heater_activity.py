import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.heater_activity import heater_activity,native_action_version


class HeaterActivityTests(unittest.TestCase):
    def test_ready_and_rest_are_not_heater_activity(self):
        for mode in ("heat","off","auto"):
            for action,expected in (("heating",True),("idle",False),("off",False),
                                    (None,None),("unknown",None),("cooling",None)):
                with self.subTest(mode=mode,action=action):
                    state=SimpleNamespace(state=mode,attributes={"hvac_action":action})
                    self.assertIs(heater_activity(state),expected)

    def test_explicit_unknown_never_falls_back_to_mode(self):
        for mode in ("heat","off"):
            for action in (None,"unavailable","unknown"):
                self.assertIsNone(heater_activity(SimpleNamespace(state=mode,
                    attributes={"hvac_action":action})))

    def test_legacy_requires_permission_when_action_absent(self):
        for mode,expected in (("heat",True),("off",False),("auto",None)):
            state=SimpleNamespace(state=mode,attributes={})
            self.assertIs(heater_activity(state),expected)
            self.assertIsNone(heater_activity(state,allow_legacy=False))

    def test_unavailable_state_overrides_cached_action(self):
        for mode in ("unavailable","unknown"):
            self.assertIsNone(heater_activity(SimpleNamespace(state=mode,
                attributes={"hvac_action":"heating"})))
        self.assertIsNone(heater_activity(None))

    def test_version_boundaries(self):
        for version in ("3.7.0","3.7.1.dev2","3.10.0","4.0.0"):
            self.assertTrue(native_action_version(version))
        for version in (None,"invalid","3.6.1.dev2","3.4.1","3","3.x.1"):
            self.assertFalse(native_action_version(version))
