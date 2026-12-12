"""Forecast presentation keeps a real booking distinct from an empty plan."""
import unittest
from datetime import timedelta

import test_observer_runtime as observer_runtime

from custom_components.hottub_manager.learning import Episode
from custom_components.hottub_manager.schedule import Occurrence


class ForecastStatusTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Reuse the isolated HA boundary without inheriting its whole test suite.
        self.runtime = observer_runtime.ObserverRuntimeTests()
        # Only this outer case owns an asyncio runner. Register patch cleanup
        # here; calling the unrun inner case's doCleanups would swallow errors
        # and leave its module/clock patches active for later test cases.
        self.runtime.addCleanup = self.addCleanup
        self.runtime.setUp()
        self.runtime.entry.options.update(
            fixed_rates_confirmed=True, cheap_rate=.066,
            standard_rate=.358828, heater_power=3)
        self.runtime.observer.calibration.episodes = [
            Episode(38, 37, 10, 4, False, "closed"),
            Episode(37.5, 36.5, 10, 4, False, "closed"),
            Episode(37, 36, 10, 4, False, "closed"),
            Episode(35, 37, 10, 1, True, "closed"),
            Episode(36, 38, 10, 1, True, "closed"),
            Episode(37, 39, 10, 1, True, "closed"),
        ]
        self.runtime.client.raw.update(
            water=37.5, heating=False, native_mode="ready",
            pump1="Off", pump2="Off", circulation=True)

    def book_tomorrow_evening(self):
        # The live case was Saturday ~18:00 with a Sunday 19:00 booking.
        self.start = self.runtime.now + timedelta(hours=25)
        self.runtime.observer.recurring = lambda now: [
            Occurrence("next-evening", self.start,
                       self.start + timedelta(minutes=30), 38.5)]

    async def flow_sample(self):
        await self.runtime.refresh()
        return await self.runtime.refresh(30)

    def assert_outside_forecast(self, result):
        self.assertEqual(result["next_session"], self.start)
        self.assertEqual(result["session_status"], "scheduled")
        self.assertEqual(result["tariff_status"], "outside_forecast_horizon")
        self.assertIsNone(result["forecast_cost"])
        self.assertIsNone(result["forecast_heat_start"])
        self.assertEqual(result["forecast_timeline"], [])
        self.assertIn("24-hour", result["reason"])
        self.runtime.hass.services.async_call.assert_not_awaited()

    async def test_measured_water_does_not_label_later_booking_as_absent(self):
        self.book_tomorrow_evening()
        result = await self.flow_sample()
        self.assert_outside_forecast(result)
        self.assertEqual(result["forecast_basis"], "reported_water")
        # Display wording cannot change the existing standby hypothesis.
        self.assertEqual(result["shadow_reason"], "standby")
        self.assertEqual(result["shadow_target"], 28)

    async def test_idle_estimate_does_not_replace_unknown_water_blocker(self):
        self.book_tomorrow_evening()
        await self.flow_sample()
        self.runtime.client.raw.update(water=None, circulation=False)
        result = await self.runtime.refresh(60)
        self.assert_outside_forecast(result)
        self.assertEqual(result["forecast_basis"], "estimated_cooling_lower")
        self.assertIn("estimated", result["reason"])
        self.assertIsNone(result["water"])
        self.assertIsNone(result["estimated_ready"])
        self.assertEqual(result["shadow_reason"], "economic_packet_water_unknown")
        self.assertEqual(result["shadow_comparison"], "withheld")
        self.assertIsNone(await self.runtime.observer.current_target_program())

    async def test_held_estimate_keeps_measurement_uncertainty(self):
        self.book_tomorrow_evening()
        await self.flow_sample()
        self.runtime.client.raw["circulation"] = False
        result = await self.runtime.refresh(60)
        self.assert_outside_forecast(result)
        self.assertEqual(result["forecast_basis"], "estimated_cooling_lower")
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.assertEqual(result["shadow_reason"], "economic_water_measurement_uncertain")
        self.assertIsNone(await self.runtime.observer.current_target_program())

    async def test_unknown_water_without_estimate_keeps_physical_blocker(self):
        self.book_tomorrow_evening()
        self.runtime.client.raw.update(water=None, circulation=False)
        result = await self.runtime.refresh()
        self.assertEqual(result["tariff_status"], "packet_water_unknown")
        self.assertEqual(result["forecast_basis"], "unavailable")
        self.assertEqual(result["shadow_comparison"], "withheld")
        self.assertIsNone(result["forecast_cost"])
        self.assertIsNone(await self.runtime.observer.current_target_program())

    async def test_booking_enters_the_cost_forecast_after_the_horizon_boundary(self):
        self.book_tomorrow_evening()
        self.start = self.runtime.now + timedelta(hours=24, seconds=30)
        result = await self.flow_sample()
        self.assert_outside_forecast(result)
        result = await self.runtime.refresh(60)
        self.assertEqual(result["tariff_status"], "advisory")
        self.assertGreater(result["forecast_cost"], 0)
        self.assertTrue(result["forecast_timeline"])

    async def test_empty_schedule_is_still_no_booking_without_water(self):
        self.runtime.client.raw.update(water=None, circulation=False)
        result = await self.runtime.refresh()
        self.assertIsNone(result["next_session"])
        self.assertEqual(result["tariff_status"], "no_booking")
        self.assertEqual(result["shadow_reason"], "standby")


if __name__ == "__main__":
    unittest.main()
