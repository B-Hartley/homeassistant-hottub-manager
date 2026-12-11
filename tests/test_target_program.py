import unittest
from dataclasses import replace
from custom_components.hottub_manager.target_program import build_program,TargetProgram
from custom_components.hottub_manager.shadow_control import Shadow

class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
                       "spa_native_mode":"ready","spa_thermal_source":"packet",
                       "spa_physical_water":37,"spa_physical_heating":False,"spa_physical_target":28}
        self.kw=dict(source="climate.spa",observed=100,now=101,schedule_revision=1,
                     session_revision=2,booking="booking",active_target=None,
                     advice={"status":"advisory","method":"thermostat"})
    def build(self,reason="planned_preheat",target=38.5,physical=None,**kwargs):
        return build_program(Shadow(target,reason,"would_change"),physical or self.physical,
                             **(self.kw|kwargs))
    def test_native_preheat_program(self):
        p,status=self.build()
        self.assertEqual(status,"candidate")
        self.assertEqual((p.before,p.target,p.schedule_revision,p.session_revision),(28,38.5,1,2))
        self.assertTrue(p.usable(145))
        self.assertFalse(p.usable(145.01))
        self.assertFalse(p.usable(99))
    def test_legacy_and_unknown_inputs_are_not_programs(self):
        for key,value in (("spa_thermal_source","legacy_entity"),("spa_physical_heating",None),
                          ("spa_physical_water",None),("spa_native_mode","hold"),
                          ("spa_target_agreement","mismatch")):
            self.assertIsNone(self.build(physical=self.physical|{key:value})[0])
    def test_ideal_duty_fallback_and_pulse_cannot_be_dispatched(self):
        for advice in ({"status":"advisory","method":"ideal_duty"},{"status":"fallback"}):
            self.assertEqual(self.build(advice=advice),(None,"thermostat_forecast_required"))
        for reason in ("bounded_boost","pre_session_pulse"):
            self.assertEqual(self.build(reason=reason),(None,"unsupported_temporary_objective"))
    def test_active_ordinary_target_must_match_booking(self):
        self.assertIsNotNone(self.build(reason="authorized_session",active_target=38.5)[0])
        self.assertIsNone(self.build(reason="authorized_session",active_target=38)[0])
        self.assertIsNone(self.build(reason="authorized_session",active_target=38.5,
            advice={"maintenance_forecast":"infeasible"})[0])
        self.assertIsNone(self.build(booking=None)[0])
    def test_setbacks_cannot_raise_target_and_invalid_revisions_rejected(self):
        for reason in ("standby","manual_finish_or_pause","grid_constraint"):
            self.assertIsNotNone(self.build(reason=reason,target=28)[0])
            self.assertIsNone(self.build(reason=reason,target=38)[0])
        self.assertIsNone(self.build(schedule_revision=True)[0])
        self.assertIsNone(self.build(target=38.2)[0])
        self.assertIsNone(self.build(now=146)[0])
        p,_=self.build()
        self.assertFalse(replace(p,observed=None).usable(101))

    def test_possibly_held_water_blocks_heating_program(self):
        p=self.physical|{"spa_water_report_may_be_held":True}
        self.assertEqual(self.build(physical=p),(None,"water_measurement_uncertain"))
        self.assertEqual(self.build(reason="authorized_session",active_target=38.5,physical=p),(None,"water_measurement_uncertain"))
        self.assertIsNotNone(self.build(reason="standby",target=28,physical=p)[0])
