import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.grid_inputs import read_grid

def state(value,unit=None):
    return SimpleNamespace(state=value,attributes={"unit_of_measurement":unit})

class GridTests(unittest.TestCase):
    def test_defaults_not_free(self):
        g=read_grid({},{"cheap_rate":0,"standard_rate":0})
        self.assertIsNone(g.cheap)
    def test_fixed_confirmed(self):
        g=read_grid({},{"cheap_rate":.07,"standard_rate":.35,"fixed_rates_confirmed":True})
        self.assertEqual(g.cheap,.07)
    def test_live_units(self):
        g=read_grid({"sensor.rate":state(".07","GBP/kWh")},{"cheap_rate_entity":"sensor.rate"})
        self.assertEqual(g.cheap,.07)
    def test_wrong_units(self):
        g=read_grid({"sensor.rate":state("7","p/kWh")},{"cheap_rate_entity":"sensor.rate"})
        self.assertIsNone(g.cheap)
    def test_no_silent_fallback(self):
        g=read_grid({},{"cheap_rate_entity":"sensor.rate","cheap_rate":.07,"fixed_rates_confirmed":True})
        self.assertIsNone(g.cheap)
    def test_grid_block(self):
        for value in ("on","unknown","unavailable"):
            g=read_grid({"binary_sensor.down":state(value)},{"power_down_entity":"binary_sensor.down"})
            self.assertTrue(g.blocked)
    def test_grid_clear(self):
        self.assertFalse(read_grid({"binary_sensor.down":state("off")},{"power_down_entity":"binary_sensor.down"}).blocked)
