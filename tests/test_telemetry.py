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

    def test_calibration_diagnostics(self):
        data={"stored_calibration_count":8,"calibration_profile":"closed",
              "forecast_blocking_reason":"joined_power_down_active"}
        r=telemetry(data,True)
        for key,value in data.items():
            self.assertEqual(r[key],value)
        for key in data:
            self.assertIsNone(telemetry(data,False)[key])

    def test_withheld_reasons_are_sanitized(self):
        data={"shadow_withheld_reasons":{"grid":2.5,"bad":float("nan"),"negative":-1,"flag":True}}
        self.assertEqual(telemetry(data,True)["shadow_withheld_reasons"],{"grid":2.5})
        self.assertEqual(telemetry(data,False)["shadow_withheld_reasons"],{})
