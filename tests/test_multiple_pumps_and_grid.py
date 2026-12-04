import unittest
from types import SimpleNamespace
from datetime import datetime,timezone
from custom_components.hottub_manager.activity_inputs import read_signals
from custom_components.hottub_manager.grid_inputs import grid_state
from custom_components.hottub_manager.recorder_normalize import normalize

class MultiPumpTests(unittest.TestCase):
    def setUp(self):
        self.bindings={"jets":"one","jets_second":"two"}
    def test_either_on(self):
        self.assertIs(read_signals({"one":SimpleNamespace(state="off"),"two":SimpleNamespace(state="on")},self.bindings).jets,True)
    def test_unknown_not_off(self):
        self.assertIsNone(read_signals({"one":SimpleNamespace(state="off")},self.bindings).jets)
    def test_both_off(self):
        self.assertIs(read_signals({k:SimpleNamespace(state="off") for k in ("one","two")},self.bindings).jets,False)
    def test_legacy(self):
        self.assertIs(read_signals({"one":SimpleNamespace(state="off")},{"jets":"one"}).jets,False)
    def test_history(self):
        t=datetime.now(timezone.utc)
        hist={k:[SimpleNamespace(state=v,last_updated=t)] for k,v in (("lid","open"),("one","off"),("two","on"))}
        changes=normalize(hist,{**self.bindings,"lid":"lid"})
        self.assertEqual(changes[-1].value,"open_with_jets")
    def test_inverted_grid(self):
        opt={"outage_entity":"grid","outage_inverted":True}
        for val,expected in (("on","clear"),("off","active"),("unavailable","unknown")):
            self.assertEqual(grid_state({"grid":SimpleNamespace(state=val)},opt,"outage"),expected)
    def test_normal_grid(self):
        self.assertEqual(grid_state({"grid":SimpleNamespace(state="on")},{"outage_entity":"grid"},"outage"),"active")
