import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.economic_blocks import EconomicBlocks

class SetpointShadowTests(unittest.TestCase):
    def test_booked_target_supersedes_fractional_thermostat_plan(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        advice={"status":"advisory","method":"thermostat","target":39.5,
                "timeline":[{"start":now.isoformat(),"end":(now+timedelta(minutes=15)).isoformat(),
                "allowed":True,"price":.1,"heating_minutes":5,"setpoint":39.5}]}
        block=EconomicBlocks()
        self.assertEqual(block.update(now,advice,38,"booking",38.5,eligible=True),38.5)
        self.assertIsNone(block.update(now,advice,38,"booking",38.5,eligible=False))
        advice["target"]=38.5
        self.assertIsNone(block.update(now,advice,38,"booking",38.5,eligible=True))
