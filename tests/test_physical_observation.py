import unittest
from dataclasses import replace
from custom_components.hottub_manager.spa_transport import Frame
from custom_components.hottub_manager.physical_observation import observe

class PhysicalTests(unittest.TestCase):
    def setUp(self):
        self.f=Frame(1,100,38.5,26.5,40,True,"Celsius","High")
    def test_fresh(self):
        r=observe(self.f,102,38.5)
        self.assertEqual(r["spa_status"],"fresh_high_range")
        self.assertEqual(r["spa_packet_age"],2)
        self.assertEqual(r["spa_target_agreement"],"match")
    def test_stale(self):
        r=observe(self.f,111,38.5)
        self.assertEqual(r["spa_status"],"stale_packet")
        self.assertIsNone(r["spa_physical_target"])
    def test_missing(self):
        self.assertEqual(observe(None,100)["spa_status"],"snapshot_unavailable")
    def test_mismatch(self):
        self.assertEqual(observe(self.f,101,38)["spa_target_agreement"],"mismatch")
    def test_low(self):
        self.assertEqual(observe(replace(self.f,range_name="Low"),101)["spa_status"],"unsupported_range_or_scale")
    def test_disconnect(self):
        self.assertEqual(observe(replace(self.f,connected=False),101)["spa_status"],"disconnected")
