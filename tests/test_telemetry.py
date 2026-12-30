import unittest,json
from datetime import datetime,timezone
from custom_components.hottub_manager.telemetry import telemetry

class TelemetryTests(unittest.TestCase):
    def test_json_safe(self):
        r=telemetry({"water":37.5,"forecast_cost":0,"observed_at":datetime(2026,12,4,tzinfo=timezone.utc)},True)
        self.assertEqual(r["water"],37.5)
        self.assertEqual(r["forecast_cost"],0)
        self.assertEqual(r["observed_at"],"2026-12-04T00:00:00+00:00")
        json.dumps(r,allow_nan=False)
    def test_failed_refresh(self):
        r=telemetry({"water":38,"activity":"occupied"},False)
        self.assertFalse(r["available"])
        self.assertIsNone(r["water"])
        self.assertIsNone(r["activity"])
    def test_missing_invalid(self):
        r=telemetry({"water":float("nan"),"forecast_cost":False,"observed_at":datetime(2026,1,1)},True)
        self.assertIsNone(r["water"])
        self.assertIsNone(r["forecast_cost"])
        self.assertIsNone(r["observed_at"])
    def test_allowlist(self):
        self.assertNotIn("private_entity",telemetry({"private_entity":"secret"},True))

    def test_heating_preserves_boolean_evidence_and_unknown(self):
        for value in (True,False):
            with self.subTest(value=value):
                self.assertIs(telemetry({"heating":value},True)["heating"],value)
                self.assertIsNone(telemetry({"heating":value},False)["heating"])
        for value in (None,0,1,"heat","off"):
            with self.subTest(invalid=value):
                self.assertIsNone(telemetry({"heating":value},True)["heating"])
        self.assertIsNone(telemetry({},True)["heating"])

    def test_calibration_diagnostics(self):
        data={"stored_calibration_count":8,"calibration_profile":"closed",
              "forecast_blocking_reason":"joined_power_down_active"}
        r=telemetry(data,True)
        for key,value in data.items():
            self.assertEqual(r[key],value)
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])

    def test_session_forecast_limits_are_not_hidden_by_active_status(self):
        data={"tariff_status":"active_session","forecast_method":"thermostat",
              "forecast_maintenance":"infeasible"}
        for key,value in data.items():
            self.assertEqual(telemetry(data,True)[key],value)
            self.assertIsNone(telemetry(data,False)[key])

    def test_withheld_reasons_are_sanitized(self):
        data={"shadow_withheld_reasons":{"grid":2.5,"bad":float("nan"),"negative":-1,"flag":True}}
        self.assertEqual(telemetry(data,True)["shadow_withheld_reasons"],{"grid":2.5})
        self.assertEqual(telemetry(data,False)["shadow_withheld_reasons"],{})
    def test_last_water_diagnostics_remain_separate_from_current(self):
        data={"spa_thermal_status":"packet_water_unknown","spa_last_reported_water":37.5,
              "spa_last_reported_water_age":3612,"water":None}
        r=telemetry(data,True)
        for key,value in data.items():
            self.assertEqual(r[key],value)
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])

    def test_cooling_estimate_is_explicit_and_never_substituted_for_water(self):
        data={"water":None,"estimated_water":36.8,"estimated_water_low":36.1,
              "estimated_water_high":37.5,"estimated_water_age":3600,
              "cooling_estimate_status":"estimated","cooling_estimate_source":"packet_circulation",
              "forecast_basis":"estimated_cooling_lower","spa_circulation":False,
              "spa_water_report_may_be_held":True}
        self.assertTrue(all(telemetry(data,True)[key]==value for key,value in data.items()))
        self.assertTrue(all(telemetry(data,False)[key] is None for key in data))

    def test_physical_light_fields_preserve_unknown_and_false(self):
        for value in (True,False,None,0,1,"on"):
            data={"spa_physical_light1":value,"spa_physical_light2":value}
            for key in data:
                self.assertIs(telemetry(data,True)[key],value if type(value) is bool else None)
                self.assertIsNone(telemetry(data,False)[key])

    def test_overnight_completion_aim_is_aware_and_cleared_when_unavailable(self):
        data={"native_overnight_finish":datetime(2026,12,14,5,30,tzinfo=timezone.utc)}
        self.assertEqual(telemetry(data,True)["native_overnight_finish"],"2026-12-14T05:30:00+00:00")
        self.assertIsNone(telemetry(data,False)["native_overnight_finish"])
        self.assertIsNone(telemetry({"native_overnight_finish":"not a timestamp"},True)["native_overnight_finish"])

    def test_evening_comparison_is_allowlisted_and_invalidated_on_failure(self):
        data={"evening_comparison_status":"advisory","evening_cutoff":40,
              "evening_saving":1.24,"evening_tariff_projected":True}
        for key,value in data.items():
            self.assertEqual(telemetry(data,True)[key],value)
            self.assertIsNone(telemetry(data,False)[key])
        self.assertIsNone(telemetry({"evening_saving":float("nan")},True)["evening_saving"])

    def test_booking_assessment_is_qualified_history_not_a_live_temperature(self):
        data={"session_readiness_status":"sample_after_start",
              "session_readiness_start":datetime(2026,12,14,6,tzinfo=timezone.utc),
              "session_readiness_sample_at":datetime(2026,12,14,6,1,tzinfo=timezone.utc),
              "session_readiness_water":38,"session_readiness_target":38.5,
              "session_readiness_shortfall":.5,"session_readiness_offset_seconds":60}
        r=telemetry(data,True)
        self.assertEqual(r["session_readiness_start"],"2026-12-14T06:00:00+00:00")
        self.assertEqual(r["session_readiness_sample_at"],"2026-12-14T06:01:00+00:00")
        self.assertEqual(r["session_readiness_water"],38)
        self.assertEqual(r["session_readiness_shortfall"],.5)
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])

    def test_earlier_booking_context_is_separate_from_near_start_measurement(self):
        stamp=datetime(2026,12,14,5,39,tzinfo=timezone.utc)
        data={"session_readiness_status":"no_qualified_sample",
              "session_readiness_prior_water":38,
              "session_readiness_prior_at":stamp,
              "session_readiness_prior_offset_seconds":-1260}
        result=telemetry(data,True)
        self.assertEqual(result["session_readiness_prior_water"],38)
        self.assertEqual(result["session_readiness_prior_at"],stamp.isoformat())
        self.assertEqual(result["session_readiness_prior_offset_seconds"],-1260)
        self.assertIsNone(result["session_readiness_water"])
        self.assertIsNone(result["session_readiness_shortfall"])
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])

    def test_probe_observation_is_allowlisted_advisory_history(self):
        stamp=datetime(2026,12,14,6,tzinfo=timezone.utc)
        data={"measurement_observation_status":"qualified_report_observed",
              "measurement_observation_at":stamp,
              "measurement_observation_target":28,
              "measurement_observation_flow_seconds":5,
              "measurement_observation_flow_span_seconds":55,
              "measurement_observation_water":38,
              "measurement_observation_sample_seconds":60,
              "measurement_observation_heating_seen":False}
        r=telemetry(data,True)
        for k,v in data.items():
            self.assertEqual(r[k],stamp.isoformat() if k.endswith("_at") else v)
            self.assertIsNone(telemetry(data,False)[k])

    def test_measurement_opportunity_is_read_only_allowlisted_preview(self):
        stamp=datetime(2026,12,14,18,57,tzinfo=timezone.utc)
        data={"measurement_preheat_status":"preheat_committed",
              "measurement_booking_status":"candidate_only",
              "measurement_booking_at":stamp,"measurement_booking_deadline":stamp}
        r=telemetry(data,True)
        for key,value in data.items():
            self.assertEqual(r[key],stamp.isoformat() if isinstance(value,datetime) else value)
            self.assertIsNone(telemetry(data,False)[key])

    def test_cooling_anchor_diagnostics_are_history_not_temperature_inputs(self):
        data={"cooling_last_reset_reason":"lid_not_confirmed_closed",
              "cooling_last_anchor_loss_reason":"physical_packet_unavailable",
              "cooling_anchor_loss_count":1}
        for key,value in data.items():
            self.assertEqual(telemetry(data,True)[key],value)
            self.assertIsNone(telemetry(data,False)[key])

    def test_adaptive_native_timing_diagnostics_are_separate_and_fail_closed(self):
        stamp=datetime(2026,12,14,18,30,tzinfo=timezone.utc)
        data={"native_schedule_revised_start":stamp,
              "native_schedule_current_basis":"qualified_water_with_allowance",
              "native_schedule_rechecks":2}
        result=telemetry(data,True)
        self.assertEqual(result["native_schedule_revised_start"],stamp.isoformat())
        self.assertEqual(result["native_schedule_current_basis"],data["native_schedule_current_basis"])
        self.assertEqual(result["native_schedule_rechecks"],2)
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])
