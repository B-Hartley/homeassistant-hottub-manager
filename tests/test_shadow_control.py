import unittest
from datetime import datetime,timezone,timedelta
from custom_components.hottub_manager.shadow_control import shadow
from custom_components.hottub_manager.grid_inputs import GridInputs
from custom_components.hottub_manager.event_inputs import Feed

class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,1,1,12,tzinfo=timezone.utc)
        self.args=dict(physical={"spa_status":"fresh_high_range","spa_target_agreement":"match","spa_physical_target":36},
            grid=GridInputs(.1,.3,"not_configured","clear"),feed=Feed(status="fresh"),
            event_down=False,paused=False,active_target=None,advice={"status":"advisory","heat_start":self.now},
            water=36,session_target=38.5,native_down_configured=True)
    def check(self,**kwargs):
        return shadow(self.now,**{**self.args,**kwargs})
    def test_preheat(self):
        r=self.check()
        self.assertEqual((r.target,r.reason,r.comparison),(38.5,"planned_preheat","would_change"))
    def test_wait(self):
        self.assertEqual(self.check(advice={"status":"advisory","heat_start":self.now+timedelta(hours=1)}).target,28)
    def test_active(self):
        self.assertEqual(self.check(active_target=36).comparison,"match")
    def test_active_down(self):
        self.assertEqual(self.check(event_down=True,active_target=38.5,boost=True).target,28)
    def test_outage(self):
        self.assertEqual(self.check(grid=GridInputs(.1,.3,"clear","active")).target,28)
    def test_unverified(self):
        self.assertIsNone(self.check(physical={"spa_status":"stale_packet"}).target)
    def test_unmapped(self):
        self.assertIsNone(self.check(native_down_configured=False).target)
    def test_stale_feed(self):
        self.assertIsNone(self.check(feed=Feed(status="stale")).target)
    def test_no_model(self):
        self.assertIsNone(self.check(advice={"status":"awaiting_calibration_or_tariffs"}).target)
    def test_pause(self):
        self.assertEqual(self.check(paused=True).target,28)
    def test_invalid_increment(self):
        self.assertIsNone(self.check(active_target=38.3).target)
