"""Diagnostics are optional, read-only, bounded and independent of frame trust."""
import json
import unittest
from types import SimpleNamespace

from custom_components.hottub_manager.connection_health import (
    decode_connection_health, read_connection_health, telemetry_connection_health,
)
from custom_components.hottub_manager.spa_frames import provider
from custom_components.hottub_manager.telemetry import telemetry


def sample(**updates):
    return {"tcp_open": True, "status_connected": True, "attempts": 4,
            "tcp_failures": 2, "status_losses": 1, "outage_seconds": None,
            "status_age_seconds": .45, "last_tcp_error_type": "OSError",
            "last_disconnect_reason": "read_eof", "client_version": "3.4.1.dev1",
            **updates}


class HealthTests(unittest.TestCase):
    def test_supported_diagnostics_are_allowlisted_and_json_safe(self):
        raw = sample(private_host="private", raw_exception="secret", arbitrary={"token": "hidden"})
        result = decode_connection_health(raw)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["client_version"], "3.4.1.dev1")
        self.assertEqual(result["attempts"], 4)
        self.assertEqual(result["status_age_seconds"], .5)
        self.assertNotIn("private", json.dumps(result, allow_nan=False))
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("token", json.dumps(result))

    def test_absent_clients_and_older_builds_do_not_claim_zero_failures(self):
        for client, status in ((None, "unavailable"), (object(), "unsupported")):
            with self.subTest(status=status):
                result = read_connection_health(client)
                self.assertEqual(result["status"], status)
                self.assertIsNone(result["tcp_open"])
                self.assertIsNone(result["attempts"])

    def test_malformed_fields_do_not_reach_telemetry(self):
        for key, values in {
            "attempts": (-1, True, 1.5, "2", 2**53, float("nan")),
            "tcp_failures": (-1, False),
            "status_losses": (-1, False),
            "tcp_open": (1, "yes", None),
            "status_connected": (0, "no", None),
            "status_age_seconds": (-.1, False, float("inf"), float("nan"), 10**400),
            "outage_seconds": (-1, True, float("inf")),
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    result = decode_connection_health(sample(**{key: value}))
                    self.assertEqual(result["status"], "invalid")
                    self.assertIsNone(result["attempts"])
                    json.dumps(result, allow_nan=False)

    def test_optional_labels_cannot_expose_arbitrary_provider_text(self):
        for value in ("private gateway details", {}, [], True, "x"*1000):
            with self.subTest(value=value):
                result = decode_connection_health(sample(last_tcp_error_type=value,
                    last_disconnect_reason=value, client_version=value))
                self.assertEqual(result["status"], "available")
                self.assertIsNone(result["last_tcp_error_type"])
                self.assertIsNone(result["last_disconnect_reason"])
                self.assertIsNone(result["client_version"])

    def test_getter_failures_and_async_getters_remain_optional(self):
        def broken():
            raise RuntimeError("private gateway details")

        async def asynchronous():
            self.fail("An async getter must not be awaited")

        self.assertEqual(read_connection_health(SimpleNamespace(
            get_connection_diagnostics=broken))["status"], "error")
        self.assertEqual(read_connection_health(SimpleNamespace(
            get_connection_diagnostics=asynchronous))["status"], "invalid")
        self.assertEqual(read_connection_health(SimpleNamespace(
            get_connection_diagnostics=lambda: asynchronous()))["status"], "invalid")

    def test_snapshot_revalidates_health_and_clears_stale_refresh(self):
        data = {"spa_connection": {"status": "available", **sample(), "private": "secret"}}
        result = telemetry(data, True)["spa_connection"]
        self.assertEqual(result["attempts"], 4)
        self.assertNotIn("private", result)
        self.assertEqual(telemetry(data, False)["spa_connection"]["status"], "unavailable")
        self.assertIsNone(telemetry(data, False)["spa_connection"]["attempts"])
        for invalid in (None, [], {"status": []}, {"status": "available", "attempts": -1}):
            result = telemetry_connection_health(invalid)
            self.assertNotEqual(result["status"], "available")
            json.dumps(result, allow_nan=False)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_cannot_make_missing_physical_frame_valid(self):
        client = SimpleNamespace(get_connection_diagnostics=lambda: sample(),
                                 get_control_status_snapshot=lambda: None)
        frames = provider(lambda: client, follow_replacements=True)
        self.assertIsNone(await frames())
        self.assertEqual(frames.connection_diagnostics()["status"], "available")
        self.assertIsNone(await frames())

    async def test_diagnostics_follow_only_accepted_observer_replacement(self):
        raw = {"sequence": 1, "received": 100, "target": 38, "minimum": 26.5,
               "maximum": 40, "connected": True, "scale": "Celsius", "range_name": "High"}
        client = SimpleNamespace(get_connection_diagnostics=lambda: sample(attempts=3),
                                 get_control_status_snapshot=lambda: raw)
        frames = provider(lambda: client, follow_replacements=True)
        control = provider(lambda: client)
        self.assertIsNotNone(await frames())
        self.assertIsNotNone(await control())
        client = SimpleNamespace(get_connection_diagnostics=lambda: sample(attempts=1),
                                 get_control_status_snapshot=lambda: raw)
        self.assertEqual(frames.connection_diagnostics()["status"], "unavailable")
        self.assertIsNone(await frames())
        self.assertEqual(frames.connection_diagnostics()["attempts"], 1)
        self.assertIsNotNone(await frames())
        self.assertIsNone(await control())
        self.assertEqual(control.connection_diagnostics()["status"], "unavailable")
        client = None
        self.assertIsNone(await frames())
        self.assertEqual(frames.connection_diagnostics()["status"], "unavailable")
