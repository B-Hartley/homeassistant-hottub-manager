import unittest
from dataclasses import replace
from custom_components.hottub_manager.spa_transport import Frame
from custom_components.hottub_manager.physical_observation import observe,LastPacketWater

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
    def test_thermal_status_distinguishes_heartbeat_from_water(self):
        f=replace(self.f,thermal_supported=True,water=None,heating=False)
        r=observe(f,101,38.5)
        self.assertEqual(r["spa_status"],"fresh_high_range")
        self.assertEqual(r["spa_thermal_status"],"packet_water_unknown")
        f=replace(f,water=37.5,heating=None)
        self.assertEqual(observe(f,101)["spa_thermal_status"],"packet_heating_unknown")
        f=replace(f,heating=False)
        self.assertEqual(observe(f,101)["spa_thermal_status"],"packet_numeric")

    def test_last_reported_water_never_replaces_current_or_survives_break(self):
        h=LastPacketWater()
        f=replace(self.f,thermal_supported=True,water=37.5,heating=False)
        r=observe(f,102)
        self.assertEqual(h.update(f,102,r)["spa_last_reported_water_age"],2)
        self.assertEqual(h.update(f,105,r)["spa_last_reported_water_age"],5)
        f=replace(f,sequence=2,received=130,water=None)
        r=observe(f,131)
        result=h.update(f,131,r)
        self.assertEqual(result,{"spa_last_reported_water":37.5,"spa_last_reported_water_age":31})
        self.assertIsNone(r["spa_physical_water"])
        self.assertIsNone(h.update(None,132,observe(None,132))["spa_last_reported_water"])
        self.assertIsNone(h.update(f,133,r)["spa_last_reported_water"])

    def test_light_packet_state_requires_fresh_connected_compatible_frame(self):
        f=replace(self.f,light1=True,light2=False)
        r=observe(f,101)
        self.assertIs(r["spa_physical_light1"],True)
        self.assertIs(r["spa_physical_light2"],False)
        for r in (observe(f,111),observe(replace(f,connected=False),101),observe(None,101),
                  observe(replace(f,range_name="Low"),101)):
            self.assertIsNone(r["spa_physical_light1"])
            self.assertIsNone(r["spa_physical_light2"])
