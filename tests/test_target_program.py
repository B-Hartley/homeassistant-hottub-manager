import unittest
from dataclasses import replace
from custom_components.hottub_manager.target_program import build_program,build_native_program,TargetProgram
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

    def test_idle_packet_can_remove_demand_without_claiming_measured_water(self):
        physical=self.physical|{"spa_physical_target":38.5,"spa_physical_water":None,
                                "spa_physical_heating":None,"spa_water_report_may_be_held":True}
        for reason in ("standby","manual_finish_or_pause","grid_constraint"):
            with self.subTest(reason=reason):
                program,status=self.build(reason=reason,target=28,physical=physical)
                self.assertEqual(status,"candidate")
                self.assertTrue(program.usable(101))
                self.assertFalse(program.requires_thermal)
                self.assertEqual((program.before,program.target),(38.5,28))
        self.assertIsNone(self.build(physical=physical)[0])
        self.assertIsNone(self.build(reason="authorized_session",active_target=38.5,
                                     physical=physical)[0])

    def test_setback_retains_physical_identity_mode_and_target_requirements(self):
        physical=self.physical|{"spa_physical_target":38.5,"spa_physical_water":None}
        for key,value in (("spa_status","stale_packet"),("spa_status","disconnected"),
                          ("spa_status","unsupported_range_or_scale"),
                          ("spa_native_mode","rest"),("spa_native_mode","hold"),
                          ("spa_target_agreement","mismatch"),
                          ("spa_physical_target",None),("spa_physical_target",27.5),
                          ("spa_physical_target",38.2)):
            with self.subTest(key=key,value=value):
                self.assertIsNone(self.build(reason="grid_constraint",target=28,
                                             physical=physical|{key:value})[0])

    def test_thermal_exception_cannot_be_relabelled_as_heating_or_invalid_standby(self):
        program,_=self.build(reason="standby",target=28)
        self.assertFalse(program.requires_thermal)
        for changed in (replace(program,target=28.5),replace(program,before=27.5),
                        replace(program,target=True),replace(program,before=float("nan")),
                        replace(program,reason="pre_session_pulse")):
            self.assertTrue(changed.requires_thermal)
            self.assertFalse(changed.usable(101))
        # A scheduled 28-degree target remains a heating objective, even if it
        # happens to be equal to the standby value.
        self.assertTrue(replace(program,reason="authorized_session").requires_thermal)

    def test_native_program_uses_full_booking_without_numeric_water(self):
        kw={k:v for k,v in self.kw.items() if k not in ("active_target","advice")}
        physical=self.physical|{"spa_physical_water":None,"spa_water_report_may_be_held":True}
        proposal=Shadow(38.5,"planned_preheat","would_change")
        p,status=build_native_program(proposal,physical,booking_target=38.5,**kw)
        self.assertEqual(status,"candidate")
        self.assertEqual(p.strategy,"native")
        self.assertTrue(p.requires_native)
        self.assertFalse(p.requires_thermal)
        for key,value in (("spa_physical_heating",None),("spa_status","stale_packet"),
                          ("spa_native_mode","rest"),("spa_thermal_source","legacy_entity"),
                          ("spa_target_agreement","mismatch")):
            self.assertIsNone(build_native_program(proposal,physical|{key:value},booking_target=38.5,**kw)[0])
        self.assertIsNone(build_native_program(proposal,physical,booking_target=38,**kw)[0])
        self.assertIsNone(self.build(physical=physical)[0])
        self.assertFalse(replace(p,strategy="unexpected").usable(101))

    def test_native_physical_minimum_is_not_the_requested_minimum(self):
        kw={k:v for k,v in self.kw.items() if k not in ("active_target","advice")}
        for baseline in (26.5,27,27.5):
            physical=self.physical|{"spa_physical_target":baseline}
            for target,reason in ((28,"standby_restore"),(38.5,"planned_preheat")):
                p,status=build_native_program(Shadow(target,reason,"would_change"),
                    physical,booking_target=38.5,**kw)
                self.assertEqual(status,"candidate")
                self.assertEqual((p.before,p.target),(baseline,target))
                self.assertTrue(p.requires_native)
                self.assertFalse(replace(p,target=26.5).usable(101))
            self.assertIsNone(self.build(physical=physical)[0])
        for baseline in (26,26.7,40.5,True,None):
            physical=self.physical|{"spa_physical_target":baseline}
            self.assertIsNone(build_native_program(Shadow(38.5,"planned_preheat","would_change"),
                physical,booking_target=38.5,**kw)[0])
