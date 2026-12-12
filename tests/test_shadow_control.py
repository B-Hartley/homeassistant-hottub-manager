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

    def test_specific_physical_reasons_and_recovery(self):
        for status in ("snapshot_unavailable","stale_packet","disconnected","unsupported_range_or_scale"):
            result=self.check(physical={"spa_status":status})
            self.assertEqual((result.reason,result.comparison),("physical_"+status,"withheld"))
            self.assertIsNone(result.target)
        p={**self.args["physical"],"spa_target_agreement":"mismatch"}
        self.assertEqual(self.check(physical=p).reason,"physical_target_mismatch")
        self.assertEqual(self.check().target,38.5)
    def test_specific_economic_reasons(self):
        for status in ("infeasible","native_rates_unavailable","native_rates_incomplete",
                       "invalid_planning_inputs","awaiting_calibration_or_tariffs","grid_blocked_or_unknown"):
            result=self.check(advice={"status":status})
            self.assertEqual((result.reason,result.target),("economic_"+status,None))

    def test_native_modes_override_session_and_grid_objectives(self):
        for mode in ("rest","ready_in_rest","hold","standby","priming","unknown"):
            physical={**self.args["physical"],"spa_native_mode":mode}
            for extra in ({"active_target":38.5},{"event_down":True}):
                result=self.check(physical=physical,**extra)
                self.assertEqual((result.target,result.reason),(None,"native_mode_inhibited"))

    def test_uncertain_water_has_precise_reason_and_no_target(self):
        r=self.check(advice={"status":"water_measurement_uncertain"},water=None)
        self.assertEqual((r.target,r.reason,r.comparison),(None,"economic_water_measurement_uncertain","withheld"))

    def test_no_booking_is_standby_without_water_but_respects_grid(self):
        r=self.check(advice={"status":"no_booking"},water=None,session_target=None)
        self.assertEqual((r.target,r.reason),(28,"standby"))
        r=self.check(advice={"status":"no_booking"},water=None,session_target=None,
                     grid=GridInputs(.1,.3,"unknown","clear"))
        self.assertIsNone(r.target)
