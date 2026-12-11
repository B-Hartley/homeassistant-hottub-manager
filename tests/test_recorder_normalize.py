import unittest
from datetime import datetime,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.recorder_normalize import normalize

def state(value,**attrs):
    return SimpleNamespace(state=value,attributes=attrs,last_updated=datetime(2026,12,4,tzinfo=timezone.utc))

class NormalizeTests(unittest.TestCase):
    def test_climate(self):
        r=normalize({"c":[state("heat",current_temperature=38)]},{"climate":"c"})
        self.assertEqual([(x.field,x.value) for x in r],[("water",38),("heating",True)])
    def test_unknown(self):
        r=normalize({"c":[state("unavailable",current_temperature=38)]},{"climate":"c"})
        self.assertTrue(all(x.value is None for x in r))
    def test_profile(self):
        r=normalize({"l":[state("HalfOpen")],"j":[state("off")]},{"lid":"l","jets":"j"})
        self.assertEqual(r[-1].value,"half_open_no_jets")
    def test_units(self):
        self.assertIsNone(normalize({"a":[state("50",unit_of_measurement="°F")]},{"outside":"a"})[0].value)

    def test_native_action_and_upgrade_boundary(self):
        rows=[state("heat",current_temperature=38),
              state("heat",current_temperature=38,hvac_action="idle"),
              state("heat",current_temperature=38,hvac_action="idle"),
              state("off",current_temperature=38,hvac_action="heating"),
              state("heat",current_temperature=38),
              state("heat",current_temperature=38,hvac_action=None)]
        values=[x.value for x in normalize({"c":rows},{"climate":"c"}) if x.field=="heating"]
        self.assertEqual(values,[True,None,False,True,None,None])

    def test_modern_only_history(self):
        rows=[state("heat",current_temperature=38,hvac_action="idle"),
              state("heat",current_temperature=38,hvac_action="heating")]
        values=[x.value for x in normalize({"c":rows},{"climate":"c"}) if x.field=="heating"]
        self.assertEqual(values,[False,True])
