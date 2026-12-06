import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.economic_blocks import EconomicBlocks

class BoundaryIntentTests(unittest.TestCase):
    def test_short_residual_interval_withholds(self):
        now=datetime(2026,12,6,5,14,45,tzinfo=timezone.utc)
        b=EconomicBlocks()
        def advice(t,end,minutes):
            return {"status":"advisory","timeline":[{"start":t.isoformat(),
                    "end":end.isoformat(),"price":.07,"allowed":True,"heating_minutes":minutes}]}
        self.assertIsNone(b.update(now,advice(now,now+timedelta(seconds=15),0),38,"a",38.5,eligible=True))
        self.assertTrue(b.boundary_pending)
        later=now+timedelta(seconds=30)
        self.assertEqual(b.update(later,advice(later,later+timedelta(minutes=14),14),38,"a",38.5,eligible=True),38.5)
        self.assertFalse(b.boundary_pending)
    def test_safety_resets_pending(self):
        b=EconomicBlocks()
        b.boundary_pending=True
        b.update(datetime.now(timezone.utc),{},38,"a",38.5,eligible=False)
        self.assertFalse(b.boundary_pending)
