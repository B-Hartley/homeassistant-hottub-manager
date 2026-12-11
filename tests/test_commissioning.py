import unittest
from custom_components.hottub_manager.commissioning import readiness
from custom_components.hottub_manager.grid_inputs import GridInputs
from custom_components.hottub_manager.event_inputs import Feed

class ReadinessTests(unittest.TestCase):
    def check(self,**kw):
        args=dict(validation={"validation_status":"within_provisional_limits","validation_source":"packet"},audit={"shadow_audit_minutes":800,"shadow_withheld_minutes":20},physical={"spa_status":"fresh_high_range","spa_target_agreement":"match","spa_native_mode":"ready","spa_thermal_source":"packet","spa_physical_water":37.5,"spa_physical_heating":False},grid=GridInputs(.1,.3,"clear","clear"),feed=Feed(),event_down=False,native_down=False,tariff_status="advisory",hysteresis={"hysteresis_status":"provisional","hysteresis_source":"packet"})
        return readiness(**{**args,**kw})
    def test_review_not_authorization(self):
        self.assertEqual(self.check()["commissioning_status"],"review_required")
    def test_inconsistent_switching(self):
        self.assertIn("thermostat_switching",self.check(hysteresis={"hysteresis_status":"inconsistent"})["commissioning_blockers"])
    def test_active_session_does_not_hide_infeasible_maintenance(self):
        result=self.check(tariff_status="active_session",maintenance_forecast="infeasible")
        self.assertEqual(result["commissioning_status"],"collecting_or_blocked")
        self.assertIn("tariff_forecast",result["commissioning_blockers"])
        self.assertEqual(self.check(tariff_status="active_session",maintenance_forecast="modeled")["commissioning_status"],"review_required")
    def test_blocked(self):
        r=self.check(audit={"shadow_audit_minutes":20,"shadow_withheld_minutes":20},event_down=True)
        self.assertIn("shadow_coverage",r["commissioning_blockers"])
        self.assertIn("shadow_withheld",r["commissioning_blockers"])
        self.assertIn("grid_clearance",r["commissioning_blockers"])

    def test_missing_native_ready_blocks_commissioning(self):
        self.assertIn("native_ready_mode",self.check(physical={"spa_status":"fresh_high_range","spa_target_agreement":"match"})["commissioning_blockers"])

    def test_legacy_validation_and_switching_cannot_certify_packet_cohort(self):
        result=self.check(validation={"validation_status":"within_provisional_limits","validation_source":"legacy_entity"},
                          hysteresis={"hysteresis_status":"provisional","hysteresis_source":"legacy_entity"})
        self.assertIn("thermal_validation",result["commissioning_blockers"])
        self.assertIn("thermostat_switching",result["commissioning_blockers"])
    def test_fresh_packet_without_numeric_thermal_fields_is_not_ready(self):
        physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
                  "spa_native_mode":"ready","spa_thermal_source":"packet",
                  "spa_physical_water":37.5,"spa_physical_heating":False}
        for change in ({"spa_physical_water":None},{"spa_physical_heating":None},
                       {"spa_physical_water":True},{"spa_thermal_source":"legacy_entity"}):
            result=self.check(physical=physical|change)
            self.assertEqual(result["commissioning_status"],"collecting_or_blocked")
            self.assertIn("physical_thermal_evidence",result["commissioning_blockers"])

    def test_held_numeric_packet_adds_measurement_blocker(self):
        result=self.check(physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
            "spa_native_mode":"ready","spa_thermal_source":"packet","spa_physical_water":37.5,
            "spa_physical_heating":False,"spa_water_report_may_be_held":True})
        self.assertEqual(result["commissioning_status"],"collecting_or_blocked")
        self.assertIn("water_measurement_uncertain",result["commissioning_blockers"])
