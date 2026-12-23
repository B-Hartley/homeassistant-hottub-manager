"""Exercise the actual observer refresh with isolated HA boundary doubles.

This deliberately runs the coordinator and its real stores/collectors, but does
not claim to replace setup/unload tests inside an installed Home Assistant.
"""
import importlib
import asyncio
import sys
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.hottub_manager.learning import Episode
from custom_components.hottub_manager.schedule_settings import default_settings


class MemoryStore:
    def __init__(self, hass, version, key):
        self.hass, self.key = hass, key

    async def async_load(self):
        return deepcopy(self.hass.storage.get(self.key))

    async def async_save(self, data):
        self.hass.storage[self.key] = deepcopy(data)


class CoordinatorBoundary:
    def __init__(self, hass, logger, **kwargs):
        self.hass = hass

    async def async_shutdown(self):
        self.shutdown_requested=True


class Client:
    def __init__(self):
        self.raw = {"sequence": 1, "received": 100, "target": 38.5,
                    "minimum": 26.5, "maximum": 40, "connected": True,
                    "scale": "Celsius", "range_name": "High"}

    def get_control_status_snapshot(self):
        return self.raw


class ObserverRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        names = ("homeassistant", "homeassistant.helpers",
                 "homeassistant.helpers.storage", "homeassistant.helpers.entity_registry",
                 "homeassistant.helpers.update_coordinator", "homeassistant.config_entries",
                 "homeassistant.util", "homeassistant.util.dt",
                 "custom_components.spaclient", "custom_components.spaclient.const")
        modules = {name: ModuleType(name) for name in names}
        for name, module in modules.items():
            parent, _, child = name.rpartition(".")
            if parent in modules:
                setattr(modules[parent], child, module)
        modules["homeassistant.helpers.storage"].Store = MemoryStore
        modules["homeassistant.helpers.entity_registry"].async_get = lambda hass: hass.registry
        modules["homeassistant.helpers.update_coordinator"].DataUpdateCoordinator = CoordinatorBoundary
        modules["homeassistant.helpers.update_coordinator"].UpdateFailed = RuntimeError
        modules["homeassistant.config_entries"].ConfigEntryState = SimpleNamespace(LOADED="loaded")
        modules["custom_components.spaclient.const"].SPA = "spa"
        self.now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        self.mono = 100.0
        modules["homeassistant.util.dt"].now = lambda: self.now
        self.modules = patch.dict(sys.modules, modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.module = importlib.import_module("custom_components.hottub_manager.coordinator")
        self.clock = patch.object(self.module, "monotonic", side_effect=lambda: self.mono)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.client = Client()
        self.source_entry = SimpleNamespace(entry_id="source", state="loaded")
        self.entity = SimpleNamespace(id="registry_id", platform="spaclient", config_entry_id="source")
        self.climate = SimpleNamespace(state="heat", attributes={"current_temperature": 36, "temperature": 38.5})
        states = {"climate.spa": self.climate,
                  "sensor.outside": SimpleNamespace(state="10", attributes={"unit_of_measurement": "°C"}),
                  "sensor.lid": SimpleNamespace(state="closed", attributes={}),
                  "switch.jets": SimpleNamespace(state="off", attributes={}),
                  "binary_sensor.people": SimpleNamespace(state="off", attributes={}),
                  "binary_sensor.down": SimpleNamespace(state="off", attributes={}),
                  "binary_sensor.outage": SimpleNamespace(state="off", attributes={})}
        self.hass = SimpleNamespace(
            states=states, config=SimpleNamespace(time_zone="UTC", units=SimpleNamespace(temperature_unit="°C")), storage={},
            registry=SimpleNamespace(async_get=lambda entity_id: self.entity),
            config_entries=SimpleNamespace(async_get_entry=lambda entry_id: self.source_entry),
            data={"spaclient": {"source": {"spa": self.client}}},
            services=SimpleNamespace(async_call=AsyncMock()),
            async_add_executor_job=AsyncMock(side_effect=lambda f: f()))
        settings = default_settings(38.5)
        for row in settings["week"]:
            row["enabled"] = False
        self.entry = SimpleNamespace(entry_id="manager",unique_id="registry_id",
            data={"thermostat": "climate.spa", "outside": "sensor.outside", "normal_target": 38.5,
                  "finish_threshold": 35.5, "net_rate": 2, "learn_from_mode": True},
            options={"schedule": settings, "activity_bindings": {
                "lid": "sensor.lid", "jets": "switch.jets", "people": "binary_sensor.people"},
                "power_down_entity": "binary_sensor.down", "outage_entity": "binary_sensor.outage"})
        self.observer = self.module.Observer(self.hass, self.entry)
        self.saved_episode = Episode(38, 37, 10, 4, False, "closed")
        self.observer.calibration.episodes = [self.saved_episode]

    async def refresh(self, seconds=0, water=36, fault=None):
        self.now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc) + timedelta(seconds=seconds)
        self.mono = 100 + seconds
        self.climate.attributes["current_temperature"] = water
        self.client.raw.update(sequence=seconds+1, received=self.mono, target=38.5, range_name="High")
        if fault == "stale":
            self.client.raw["received"] -= 11
        elif fault == "mismatch":
            self.client.raw["target"] = 38
        elif fault == "low":
            self.client.raw["range_name"] = "Low"
        elif fault == "missing":
            self.hass.data["spaclient"]["source"].pop("spa", None)
        result = await self.observer._async_update_data()
        self.hass.services.async_call.assert_not_awaited()
        return result

    async def test_water_change_mode_blocks_program_and_learning_then_collects_cold_refill(self):
        self.observer.async_request_refresh=AsyncMock()
        self.client.raw.update(water=12,heating=True,native_mode="ready",pump1="Off",pump2="Off",circulation=True)
        await self.observer.maintenance_command(command="begin_water_change",revision=0,confirm=True)
        for seconds in range(0,601,30):
            result=await self.refresh(seconds,12)
        self.assertEqual(result["water_change_status"],"active")
        self.assertEqual(result["water"],12)
        self.assertEqual(result["activity"],"maintenance")
        self.assertEqual(self.observer.target_program_snapshot().status,"water_change")
        self.assertIsNone(await self.observer.current_target_program())
        self.assertEqual(self.observer.calibration.episodes,[self.saved_episode])
        await self.observer.maintenance_command(command="finish_water_change",revision=1,confirm=True)
        for seconds in range(630,4501,30):
            self.client.raw["water"]=12+round(2.24*(seconds-630)/3600*2)/2
            result=await self.refresh(seconds,self.client.raw["water"])
        self.assertEqual(result["water_change_status"],"inactive")
        self.assertEqual(self.observer.calibration.episodes[0],self.saved_episode)
        self.assertTrue(any(e.cohort=="refill" for e in self.observer.calibration.episodes))
        self.assertEqual(result["heating_count"],0)
        self.hass.services.async_call.assert_not_awaited()

    async def test_verified_heating_episode_is_still_collected(self):
        for seconds in range(0, 1801, 30):
            result = await self.refresh(seconds, 36 + .5*(seconds//900))
        self.assertEqual(result["spa_status"], "fresh_high_range")
        self.assertEqual(len(self.observer.calibration.episodes), 2)
        self.assertEqual(self.observer.calibration.episodes[0], self.saved_episode)
        self.assertEqual(self.observer.calibration.episodes[1].hours, .5)

    async def test_unverified_readback_cannot_collect_calibration(self):
        for fault in ("missing", "stale", "mismatch", "low"):
            with self.subTest(fault=fault):
                self.observer.collector.reset()
                self.observer.calibration.episodes = [self.saved_episode]
                self.hass.data["spaclient"]["source"]["spa"] = self.client
                for seconds in range(0, 1801, 30):
                    await self.refresh(seconds, 36 + .5*(seconds//900), fault)
                self.assertEqual(self.observer.calibration.episodes, [self.saved_episode])
                self.assertEqual(self.observer.collector.samples, [])

    async def test_same_source_reload_breaks_learning_then_recovers(self):
        await self.refresh(0)
        await self.refresh(30)
        self.assertEqual(len(self.observer.collector.samples), 2)
        self.client = Client()
        self.hass.data["spaclient"]["source"]["spa"] = self.client
        result = await self.refresh(60)
        self.assertEqual(result["spa_status"], "snapshot_unavailable")
        self.assertEqual(self.observer.collector.samples, [])
        result = await self.refresh(90)
        self.assertEqual(result["spa_status"], "fresh_high_range")
        self.assertEqual(len(self.observer.collector.samples), 1)
        self.assertEqual(self.observer.calibration.episodes, [self.saved_episode])

    async def test_different_source_entry_remains_unavailable(self):
        await self.refresh(0)
        self.source_entry = SimpleNamespace(entry_id="different", state="loaded")
        self.entity.config_entry_id = "different"
        self.hass.data["spaclient"]["different"] = {"spa": Client()}
        for seconds in (30, 60, 90):
            result = await self.refresh(seconds)
            self.assertEqual(result["spa_status"], "snapshot_unavailable")
            self.assertEqual(self.observer.collector.samples, [])

    async def test_heating_unknown_for_unsupported_climate_mode(self):
        self.climate.state = "auto"
        result = await self.refresh()
        self.assertIsNone(result["heating"])
        self.assertEqual(self.observer.collector.samples, [])

    async def test_connection_diagnostics_track_same_entry_reload_only(self):
        def health(attempts):
            return {"tcp_open": True, "status_connected": True, "attempts": attempts,
                    "tcp_failures": 0, "status_losses": 0, "status_age_seconds": .1,
                    "outage_seconds": None, "private_host": "never exported"}
        self.client.get_connection_diagnostics = lambda: health(3)
        result = await self.refresh()
        self.assertEqual(result["spa_connection"]["attempts"], 3)
        self.assertNotIn("private_host", result["spa_connection"])
        self.client = Client()
        self.client.get_connection_diagnostics = lambda: health(1)
        self.hass.data["spaclient"]["source"]["spa"] = self.client
        result = await self.refresh(30)
        self.assertEqual(result["spa_status"], "snapshot_unavailable")
        self.assertEqual(result["spa_connection"]["attempts"], 1)
        self.source_entry = SimpleNamespace(entry_id="different", state="loaded")
        self.entity.config_entry_id = "different"
        self.hass.data["spaclient"]["different"] = {"spa": self.client}
        result = await self.refresh(60)
        self.assertEqual(result["spa_status"], "snapshot_unavailable")
        self.assertEqual(result["spa_connection"]["status"], "unavailable")

    async def test_optional_connection_diagnostics_cannot_stop_observation(self):
        result = await self.refresh()
        self.assertEqual(result["spa_status"], "fresh_high_range")
        self.assertEqual(result["spa_connection"]["status"], "unsupported")

        def broken():
            raise RuntimeError("private endpoint error")

        self.client.get_connection_diagnostics = broken
        result = await self.refresh(30)
        self.assertEqual(result["spa_status"], "fresh_high_range")
        self.assertEqual(result["spa_connection"]["status"], "error")

    async def test_packet_thermal_evidence_overrides_cached_entity(self):
        self.client.raw.update(water=37.5,heating=False)
        result=await self.refresh(water=36)
        self.assertEqual(result["water"],37.5)
        self.assertIs(result["heating"],False)
        self.assertEqual(result["spa_thermal_source"],"packet")
        self.assertEqual(self.observer.collector.samples[-1].water,37.5)
        self.assertFalse(self.observer.collector.samples[-1].heating)

    async def test_explicit_unknown_packet_temperature_never_uses_cache(self):
        self.client.raw.update(water=None,heating=True)
        result=await self.refresh(water=36)
        self.assertIsNone(result["water"])
        self.assertEqual(self.observer.collector.samples,[])
        self.assertEqual(result["spa_thermal_source"],"packet")
        self.assertEqual(result["spa_thermal_status"],"packet_water_unknown")

    async def test_packet_water_gap_retains_display_only_last_report(self):
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now+timedelta(hours=3)
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=30),38.5)]
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        await self.refresh()
        self.client.raw["water"]=None
        result=await self.refresh(30,water=39)
        self.assertIsNone(result["water"])
        self.assertEqual(result["spa_last_reported_water"],37.5)
        self.assertEqual(result["spa_last_reported_water_age"],30)
        self.assertEqual(result["tariff_status"],"packet_water_unknown")
        self.assertIsNone(result["estimated_ready"])
        self.assertIsNone(result["forecast_heat_start"])
        self.assertIsNone(await self.observer.current_target_program())
        self.assertIn("physical_thermal_evidence",result["commissioning_blockers"])
        self.assertEqual(self.observer.collector.samples,[])
        result=await self.refresh(60,fault="stale")
        self.assertIsNone(result["spa_last_reported_water"])

    async def test_legacy_client_remains_compatible(self):
        result=await self.refresh(water=36)
        self.assertEqual(result["spa_thermal_source"],"legacy_entity")
        self.assertEqual(result["water"],36)
        self.assertTrue(result["heating"])

    async def test_native_hold_blocks_learning_and_shadow_without_writing(self):
        self.client.raw.update(water=37.5,heating=False,native_mode="hold")
        result=await self.refresh()
        self.assertEqual(result["spa_native_mode"],"hold")
        self.assertEqual(result["tariff_status"],"native_mode_inhibited")
        self.assertIsNone(result["shadow_target"])
        self.assertEqual(result["shadow_reason"],"native_mode_inhibited")
        self.assertEqual(self.observer.collector.samples,[])

    async def test_native_event_clearance_and_packet_pumps_allow_advisory_finish(self):
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=15),38.5)]
        self.entry.options.update(auto_finish=True,power_down_entity=None,
                                  octopus_power_down_events="event.down")
        self.client.raw.update(water=38.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        for seconds in range(0,271,30):
            stamp=(begin+timedelta(seconds=seconds)).isoformat()
            self.hass.states["event.down"]=SimpleNamespace(state=stamp,attributes={
                "account_id":"example","event_type":"octopus_energy_all_octoplus_power_down_sessions",
                "joined_events":[]})
            self.hass.states["binary_sensor.people"].state="on" if seconds<=60 else "off"
            self.hass.states["sensor.lid"].state="open" if seconds<=60 else "closed"
            for key in ("binary_sensor.people","sensor.lid"):
                self.hass.states[key].attributes["source_updated_at"]=stamp
            # HA pump switches have no source timestamp. Both physical pumps
            # are independently known off from the accepted frame.
            result=await self.refresh(seconds,38.5)
        self.assertEqual(result["session_revision"],1)
        self.assertNotEqual(result["session_status"],"active")
        self.hass.services.async_call.assert_not_awaited()

    async def test_packet_unknown_pump_prevents_advisory_finish(self):
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=15),38.5)]
        self.entry.options["auto_finish"]=True
        self.client.raw.update(water=38.5,heating=False,native_mode="ready",pump1="Off",pump2=None)
        for seconds in range(0,271,30):
            stamp=(begin+timedelta(seconds=seconds)).isoformat()
            self.hass.states["binary_sensor.people"].state="on" if seconds<=60 else "off"
            self.hass.states["sensor.lid"].state="open" if seconds<=60 else "closed"
            for key in ("binary_sensor.people","sensor.lid"):
                self.hass.states[key].attributes["source_updated_at"]=stamp
            result=await self.refresh(seconds,38.5)
        self.assertEqual(result["session_revision"],0)
        self.assertEqual(result["session_status"],"active")

    async def test_observer_publishes_revision_bound_program_without_any_writes(self):
        from custom_components.hottub_manager.session_state import State
        self.observer.session_store.state=State(paused=True)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        result=await self.refresh()
        self.assertEqual(result["target_program_status"],"candidate")
        program=await self.observer.current_target_program()
        self.assertIsNotNone(program)
        self.assertTrue(self.observer.target_program_is_current(program))
        self.assertEqual((program.before,program.target,program.reason),(38.5,28,"manual_finish_or_pause"))
        self.entry.options["schedule_revision"]=1
        self.assertIsNone(await self.observer.current_target_program())
        self.assertFalse(self.observer.target_program_is_current(program))
        self.entry.options["schedule_revision"]=0
        self.mono+=46
        self.assertIsNone(await self.observer.current_target_program())
        self.hass.services.async_call.assert_not_awaited()

    async def test_final_program_check_rejects_changed_sessions_options_or_observer(self):
        from dataclasses import replace
        from custom_components.hottub_manager.session_state import State
        self.observer.session_store.state=State(paused=True)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        await self.refresh()
        program=await self.observer.current_target_program()
        self.assertTrue(self.observer.target_program_is_current(program))
        original=self.observer.session_store.state
        self.observer.session_store.state=replace(original,revision=1)
        self.assertFalse(self.observer.target_program_is_current(program))
        self.observer.session_store.state=original
        self.entry.options["net_rate"]=3
        self.assertFalse(self.observer.target_program_is_current(program))
        del self.entry.options["net_rate"]
        self.observer.session_store.save_uncertain=True
        self.assertFalse(self.observer.target_program_is_current(program))
        self.observer.session_store.save_uncertain=False
        self.observer.target_program=replace(program,observed=program.observed+1)
        self.assertFalse(self.observer.target_program_is_current(program))
        self.observer.target_program=None
        self.assertFalse(self.observer.target_program_is_current(program))
        self.observer.target_program=program
        self.assertTrue(self.observer.target_program_is_current(program))
        self.observer.begin_shutdown()
        self.assertFalse(self.observer.target_program_is_current(program))
        self.hass.services.async_call.assert_not_awaited()

    async def test_observer_breaks_program_on_source_fault(self):
        from custom_components.hottub_manager.session_state import State
        self.observer.session_store.state=State(paused=True)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        await self.refresh()
        self.assertIsNotNone(await self.observer.current_target_program())
        result=await self.refresh(30,fault="stale")
        self.assertEqual(result["target_program_status"],"physical_evidence")
        self.assertIsNone(await self.observer.current_target_program())
        self.assertEqual(self.observer.target_program_snapshot().status,"source_unavailable")

    async def test_pause_has_only_a_nonincreasing_standby_program_with_unknown_water(self):
        from custom_components.hottub_manager.session_state import State
        self.observer.session_store.state=State(paused=True)
        self.client.raw.update(water=None,heating=None,native_mode="ready",pump1="Off",pump2="Off")
        result=await self.refresh(water=None)
        self.assertEqual(result["target_program_status"],"candidate")
        program=await self.observer.current_target_program()
        self.assertEqual((program.before,program.target,program.reason),(38.5,28,"manual_finish_or_pause"))
        self.assertFalse(program.requires_thermal)
        self.assertIsNone(result["water"])
        self.hass.services.async_call.assert_not_awaited()

    async def _ready_program_and_blocked_refresh(self):
        from custom_components.hottub_manager.session_state import State
        self.observer.session_store.state=State(paused=True)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        await self.refresh()
        program=await self.observer.current_target_program()
        original_frames=self.observer.spa_frames
        entered,release=asyncio.Event(),asyncio.Event()
        async def frames():
            entered.set()
            await release.wait()
            return await original_frames()
        blocked=AsyncMock(side_effect=frames)
        blocked.connection_diagnostics=original_frames.connection_diagnostics
        self.observer.spa_frames=blocked
        refresh=asyncio.create_task(self.refresh(30))
        await entered.wait()
        self.addCleanup(release.set)
        return program,refresh,release,original_frames

    async def test_refresh_defers_with_no_old_program_until_completed_publication(self):
        old,refresh,release,_=await self._ready_program_and_blocked_refresh()
        pending=self.observer.target_program_snapshot()
        self.assertEqual(pending.status,"refreshing")
        self.assertIsNone(pending.program)
        self.assertTrue(pending.may_defer(self.mono,"climate.spa"))
        self.assertFalse(self.observer.target_program_is_current(old))
        self.assertIsNone(await self.observer.current_target_program())
        release.set()
        self.assertEqual((await refresh)["target_program_status"],"candidate")
        completed=self.observer.target_program_snapshot()
        self.assertEqual(completed.status,"ready")
        self.assertEqual(completed.generation,pending.generation)
        self.assertIsNotNone(completed.program)
        self.assertNotEqual(completed.program,old)
        self.assertTrue(self.observer.target_program_is_current(completed.program))

    async def test_slow_refresh_never_publishes_even_when_packet_and_program_are_fresh(self):
        _,refresh,release,original_frames=await self._ready_program_and_blocked_refresh()
        self.mono+=15
        self.client.raw["received"]=self.mono
        release.set()
        result=await refresh
        self.assertEqual(result["spa_status"],"fresh_high_range")
        self.assertEqual(result["target_program_status"],"refresh_timed_out")
        timed_out=self.observer.target_program_snapshot()
        self.assertEqual(timed_out.status,"refresh_timed_out")
        self.assertFalse(timed_out.may_defer(self.mono,"climate.spa"))
        self.assertIsNone(await self.observer.current_target_program())
        self.observer.spa_frames=original_frames
        await self.refresh(60)
        self.assertEqual(self.observer.target_program_snapshot().status,"ready")

    async def test_refresh_input_changes_are_immediately_nondeferrable(self):
        from dataclasses import replace
        _,refresh,release,_=await self._ready_program_and_blocked_refresh()
        self.entry.options["net_rate"]=3
        self.assertEqual(self.observer.target_program_snapshot().status,"configuration_changed")
        del self.entry.options["net_rate"]
        self.entry.options["schedule_revision"]=1
        self.assertEqual(self.observer.target_program_snapshot().status,"configuration_changed")
        del self.entry.options["schedule_revision"]
        state=self.observer.session_store.state
        self.observer.session_store.state=replace(state,revision=state.revision+1)
        self.assertEqual(self.observer.target_program_snapshot().status,"configuration_changed")
        self.observer.session_store.state=state
        self.observer.session_store.save_uncertain=True
        self.assertEqual(self.observer.target_program_snapshot().status,"storage_uncertain")
        self.observer.session_store.save_uncertain=False
        self.climate.state="unavailable"
        self.assertEqual(self.observer.target_program_snapshot().status,"source_unavailable")
        self.climate.state="heat"
        self.entry.data["thermostat"]="climate.other"
        self.assertEqual(self.observer.target_program_snapshot().status,"configuration_changed")
        self.entry.data["thermostat"]="climate.spa"
        release.set()
        await refresh

    async def test_cancelled_observation_cannot_leave_refresh_permission(self):
        old,refresh,_,_=await self._ready_program_and_blocked_refresh()
        refresh.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await refresh
        snapshot=self.observer.target_program_snapshot()
        self.assertEqual(snapshot.status,"failed")
        self.assertFalse(snapshot.may_defer(self.mono,"climate.spa"))
        self.assertFalse(self.observer.target_program_is_current(old))
        self.assertIsNone(await self.observer.current_target_program())
        self.assertEqual(self.observer._operations,0)

    async def test_observations_are_serialized_and_retirement_rejects_queued_refresh(self):
        _,first,release,_=await self._ready_program_and_blocked_refresh()
        generation=self.observer.target_program_snapshot().generation
        second=asyncio.create_task(self.observer._async_update_data())
        await asyncio.sleep(0)
        self.assertEqual(self.observer.spa_frames.await_count,1)
        self.assertEqual(self.observer.target_program_snapshot().generation,generation)
        self.assertFalse(second.done())
        self.observer.begin_shutdown()
        self.assertEqual(self.observer.target_program_snapshot().status,"closed")
        release.set()
        await first
        with self.assertRaisesRegex(ValueError,"unloading"):
            await second
        self.assertEqual(self.observer.spa_frames.await_count,1)
        self.assertIsNone(await self.observer.current_target_program())
        self.assertEqual(self.observer._operations,0)


    async def test_telegram_mutations_use_actual_planner_and_receipts(self):
        from custom_components.hottub_manager.telegram_dispatch import Event
        self.observer.data={}
        self.observer.last_update_success=True
        event=Event("bot",-1,7,"msg:-1:3",self.now.timestamp(),"/tub_sched_off")
        allowed={("bot",-1,7)}
        outcome,_=await self.observer.telegram_command(event,allowed,lambda:False)
        self.assertEqual(outcome.status,"unauthorized_or_stale")
        self.assertFalse(self.observer.session_store.state.paused)
        outcome,message=await self.observer.telegram_command(event,allowed,lambda:True)
        self.assertEqual(outcome.status,"accepted")
        self.assertTrue(self.observer.session_store.state.paused)
        self.assertIn("Existing heating controls remain in charge",message)
        outcome,_=await self.observer.telegram_command(event,allowed,lambda:True)
        self.assertEqual(outcome.status,"duplicate")
        self.assertEqual(self.observer.session_store.state.revision,1)
        self.hass.services.async_call.assert_not_awaited()

    async def test_uncertain_telegram_save_latches_all_planner_changes(self):
        from custom_components.hottub_manager.telegram_dispatch import Event
        self.observer.data={}
        self.observer.last_update_success=True
        store=self.observer.session_store
        event=Event("bot",-1,7,"msg:-1:4",self.now.timestamp(),"/tub_sched_off")
        allowed={("bot",-1,7)}
        old_save=store.storage.async_save
        async def ambiguous(value):
            await old_save(value)
            raise OSError("ambiguous save")
        store.storage.async_save=ambiguous
        with self.assertRaises(OSError):
            await self.observer.telegram_command(event,allowed,lambda:True)
        self.assertTrue(store.save_uncertain)
        self.assertIsNone(await self.observer.current_target_program())
        with self.assertRaises(RuntimeError):
            await self.observer.telegram_command(event,allowed,lambda:True)
        with self.assertRaises(RuntimeError):
            await store.command("pause",self.now.timestamp(),(),0)
        store.storage.async_save=old_save
        await store.load()
        self.assertTrue(store.state.paused)
        outcome,_=await self.observer.telegram_command(event,allowed,lambda:True)
        self.assertEqual(outcome.status,"duplicate")
        self.assertEqual(store.state.revision,1)
        self.hass.services.async_call.assert_not_awaited()


    async def test_atomic_frame_sources_enable_only_qualified_advisory_finish(self):
        import json
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=15),38.5)]
        self.entry.options.update(auto_finish=True,activity_evidence_bindings={
            "people":"sensor.people_frame","lid":"sensor.lid_frame"})
        self.client.raw.update(water=38.5,heating=False,native_mode="ready",pump1="Off",pump2="Off")
        for seconds in range(0,421,30):
            stamp=(begin+timedelta(seconds=seconds)).timestamp()
            occupied=seconds<=60
            people="on" if occupied else "off"
            lid="open" if occupied else "closed"
            self.hass.states["binary_sensor.people"].state=people
            self.hass.states["sensor.lid"].state=lid
            for key,kind,value in (("people","occupancy",people),("lid","classification",lid)):
                # Break the closed-lid continuity with an unverified
                # classification after 120 seconds. No fallback.
                if key=="lid" and seconds==180:
                    value="unknown"
                self.hass.states["sensor."+key+"_frame"]=SimpleNamespace(
                    state=json.dumps({"v":1,"kind":kind,"at":stamp,"value":value}),attributes={})
            result=await self.refresh(seconds,38.5)
            if seconds<=360:
                self.assertEqual(result["session_revision"],0)
        self.assertEqual(result["session_revision"],1)
        self.assertNotEqual(result["session_status"],"active")
        self.hass.services.async_call.assert_not_awaited()

    async def test_circulation_estimate_can_forecast_but_not_learn_or_create_program(self):
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now+timedelta(hours=3)
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=30),38.5)]
        self.observer.calibration.episodes=[
            Episode(38,37,10,4,False,"closed"),
            Episode(37.5,36.5,10,4,False,"closed"),
            Episode(37,36,10,4,False,"closed")]
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=True)
        await self.refresh()
        result=await self.refresh(30)
        self.assertEqual(result["cooling_estimate_status"],"circulation_sample")
        self.client.raw.update(water=None,circulation=False)
        result=await self.refresh(60,water=39)
        self.assertIsNone(result["water"])
        self.assertIsNotNone(result["estimated_water"])
        self.assertEqual(result["forecast_basis"],"estimated_cooling_lower")
        self.assertIsNotNone(result["forecast_heat_start"])
        self.assertIsNone(result["estimated_ready"])
        self.assertIsNone(await self.observer.current_target_program())
        self.assertEqual(self.observer.collector.samples,[])
        self.assertIn("physical_thermal_evidence",result["commissioning_blockers"])
        self.assertEqual(result["shadow_comparison"],"withheld")
        self.hass.services.async_call.assert_not_awaited()
        self.client.raw["heating"]=True
        result=await self.refresh(90)
        self.assertIsNone(result["estimated_water"])
        self.assertIsNone(result["forecast_heat_start"])
        self.assertEqual(result["forecast_basis"],"unavailable")

    async def test_repeated_idle_numeric_water_uses_provisional_forecast(self):
        from custom_components.hottub_manager.schedule import Occurrence
        begin=self.now+timedelta(hours=3)
        self.observer.recurring=lambda now:[Occurrence("test",begin,begin+timedelta(minutes=30),38.5)]
        self.observer.calibration.episodes=[Episode(38,37,10,4,False,"closed"),
            Episode(37.5,36.5,10,4,False,"closed"),Episode(37,36,10,4,False,"closed")]
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off",circulation=True)
        await self.refresh()
        await self.refresh(30)
        self.client.raw["circulation"]=False
        result=await self.refresh(60)
        self.assertEqual(result["water"],37.5)
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.assertEqual(result["forecast_basis"],"estimated_cooling_lower")
        self.assertIsNone(result["estimated_ready"])
        self.assertIn("water_measurement_uncertain",result["commissioning_blockers"])
        self.assertEqual(self.observer.collector.samples,[])
        self.assertEqual(result["shadow_comparison"],"withheld")
        self.assertIsNone(await self.observer.current_target_program())
        duplicate=await self.refresh(60)
        self.assertEqual(duplicate["estimated_water"],result["estimated_water"])
        self.hass.services.async_call.assert_not_awaited()

    async def test_native_action_fallback_and_packet_priority(self):
        self.climate.attributes["hvac_action"]="idle"
        result=await self.refresh()
        self.assertIs(result["heating"],False)
        self.climate.attributes["hvac_action"]="heating"
        self.climate.state="off"
        result=await self.refresh(30)
        self.assertIs(result["heating"],True)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready")
        result=await self.refresh(60)
        self.assertIs(result["heating"],False)
        self.client.raw["heating"]=None
        result=await self.refresh(90)
        self.assertIsNone(result["heating"])

    async def test_modern_client_missing_action_cannot_infer_heater_mode(self):
        self.client.get_connection_diagnostics=lambda: {
            "client_version":"3.7.1.dev2","tcp_open":True,"status_connected":True,
            "attempts":1,"tcp_failures":0,"status_losses":0}
        result=await self.refresh()
        self.assertIsNone(result["heating"])
        self.assertEqual(self.observer.collector.samples,[])

    async def test_native_action_loss_does_not_restore_legacy_inference(self):
        self.climate.attributes["hvac_action"]="idle"
        result=await self.refresh()
        self.assertIs(result["heating"],False)
        del self.climate.attributes["hvac_action"]
        result=await self.refresh(30)
        self.assertIsNone(result["heating"])
        self.assertEqual(self.observer.collector.samples,[])

    async def test_idle_numeric_packet_uncertain_without_learned_model(self):
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",pump1="Off",pump2="Off",circulation=False)
        result=await self.refresh()
        self.assertEqual(result["water"],37.5)
        self.assertEqual(result["spa_water_sampling"],"idle_report_unverified")
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.assertIsNone(result["estimated_water"])
        self.assertEqual(self.observer.collector.samples,[])
        self.assertIn("water_measurement_uncertain",result["commissioning_blockers"])
        self.client.raw["circulation"]=True
        result=await self.refresh(30)
        self.assertEqual(result["spa_water_sampling"],"flow_settling")
        self.assertTrue(result["spa_water_report_may_be_held"])
        result=await self.refresh(60)
        self.assertEqual(result["spa_water_sampling"],"flow_sample")
        self.assertFalse(result["spa_water_report_may_be_held"])
        self.assertEqual(len(self.observer.collector.samples),1)
        self.hass.services.async_call.assert_not_awaited()

    async def test_idle_packets_bridge_cooling_validation_not_learning(self):
        self.observer.calibration.episodes=[Episode(38,37,10,4,False,"closed"),
            Episode(37.5,36.5,10,4,False,"closed"),Episode(37,36,10,4,False,"closed")]+[
            Episode(35,37,10,1,True,"closed")]*3
        initial=list(self.observer.calibration.episodes)
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=True)
        await self.refresh()
        await self.refresh(30)
        self.client.raw.update(circulation=False,water=None)
        for t in range(60,1860,30):
            result=await self.refresh(t)
            self.assertEqual(result["validation_cooling_endpoint_count"],0)
            self.assertEqual(self.observer.collector.samples,[])
        self.client.raw.update(circulation=True,water=37.5)
        await self.refresh(1860)
        result=await self.refresh(1890)
        self.assertEqual(result["validation_cooling_endpoint_count"],1)
        self.assertEqual(result["validation_cooling_count"],1)
        self.assertEqual(self.observer.calibration.episodes,initial)
        self.assertEqual(self.hass.storage["hottub_manager.manager.validation.packet"]["cooling_endpoint_flags"],[True])
        self.hass.services.async_call.assert_not_awaited()

    async def test_occupancy_interrupts_unmeasured_cooling_validation(self):
        self.observer.calibration.episodes=[Episode(38,37,10,4,False,"closed")]*3+[
            Episode(35,37,10,1,True,"closed")]*3
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=True)
        await self.refresh()
        await self.refresh(30)
        self.client.raw.update(circulation=False,water=None)
        await self.refresh(60)
        self.assertIsNotNone(self.observer.validator.packet.start)
        self.hass.states["binary_sensor.people"].state="on"
        await self.refresh(90)
        self.assertIsNone(self.observer.validator.packet.start)
        self.hass.services.async_call.assert_not_awaited()

    async def test_natural_packet_switch_candidate_preserves_strict_cohort(self):
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        for t in range(0,301,30):
            result=await self.refresh(t)
            self.assertEqual(result["switch_candidate_start_count"],0)
        self.client.raw.update(circulation=True,heating=True,water=37.5)
        result=await self.refresh(330)
        self.assertEqual(result["switch_candidate_start_count"],0)
        result=await self.refresh(360)
        self.assertEqual(result["switch_candidate_start_count"],1)
        self.assertEqual(result["switch_candidate_start_offset"],1.0)
        self.assertEqual(result["switch_candidate_start_lag"],30)
        self.assertEqual(result["hysteresis_start_count"],0)
        self.assertEqual(result["hysteresis_status"],"insufficient_evidence")
        self.assertIn("thermostat_switching",result["commissioning_blockers"])
        rows=self.hass.storage["hottub_manager.manager.switching_candidates"]
        self.assertEqual(len(rows["starts"]),1)
        restored=type(self.observer.hysteresis)(self.hass,"manager")
        await restored.load()
        self.assertEqual(restored.summary()["switch_candidate_start_count"],1)
        self.assertEqual(restored.summary()["hysteresis_start_count"],0)
        self.assertIsNone(restored.candidate_live.last)
        self.hass.services.async_call.assert_not_awaited()

    async def test_switch_candidate_occupancy_breaks_pending_observation(self):
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        for t in range(0,301,30):
            await self.refresh(t)
        self.client.raw.update(circulation=True,heating=True)
        await self.refresh(330)
        self.hass.states["binary_sensor.people"].state="on"
        result=await self.refresh(360)
        self.assertEqual(result["switch_candidate_start_count"],0)
        self.assertIsNone(self.observer.hysteresis.candidate_live.pending)
        self.hass.states["binary_sensor.people"].state="off"
        result=await self.refresh(390)
        self.assertEqual(result["switch_candidate_start_count"],0)

    async def test_no_booking_with_uncertain_water_remains_advisory_standby(self):
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        result=await self.refresh()
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.assertEqual(result["tariff_status"],"no_booking")
        self.assertEqual(result["shadow_reason"],"standby")
        self.assertEqual(result["shadow_target"],28)
        self.assertEqual(result["reason"],"No upcoming session")
        self.assertIsNone(result["forecast_heat_start"])
        self.assertIsNone(result["estimated_ready"])
        self.client.raw["water"]=None
        result=await self.refresh(30)
        self.assertEqual(result["tariff_status"],"no_booking")
        self.assertEqual(result["target_program_status"],"candidate")
        program=await self.observer.current_target_program()
        self.assertEqual((program.target,program.reason),(28,"standby"))
        self.assertFalse(program.requires_thermal)
        self.hass.services.async_call.assert_not_awaited()

    async def test_water_uncertainty_does_not_hide_grid_pause_or_native_mode(self):
        from custom_components.hottub_manager.schedule import Occurrence
        from dataclasses import replace
        start=self.now+timedelta(hours=3)
        self.observer.recurring=lambda now:[Occurrence("test",start,start+timedelta(minutes=30),38.5)]
        self.client.raw.update(water=37.5,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        result=await self.refresh()
        self.assertEqual(result["tariff_status"],"water_measurement_uncertain")
        self.assertEqual(result["shadow_reason"],"economic_water_measurement_uncertain")
        self.assertIsNone(result["shadow_target"])
        self.hass.states["binary_sensor.down"].state="on"
        result=await self.refresh(30)
        self.assertEqual(result["tariff_status"],"grid_blocked_or_unknown")
        self.hass.states["binary_sensor.down"].state="off"
        self.client.raw["native_mode"]="hold"
        result=await self.refresh(60)
        self.assertEqual(result["tariff_status"],"native_mode_inhibited")
        self.client.raw["native_mode"]="ready"
        self.observer.session_store.state=replace(self.observer.session_store.state,paused=True)
        result=await self.refresh(90)
        self.assertEqual(result["tariff_status"],"paused")
        self.assertEqual(result["shadow_reason"],"manual_finish_or_pause")
        self.assertIsNone(result["estimated_ready"])
        self.hass.services.async_call.assert_not_awaited()

    async def test_upcoming_start_excludes_current_and_paused_sessions(self):
        from dataclasses import replace
        from custom_components.hottub_manager.schedule import Occurrence
        later=self.now+timedelta(hours=2)
        self.observer.recurring=lambda now:[
            Occurrence("current",self.now,self.now+timedelta(minutes=30),38),
            Occurrence("future",later,later+timedelta(minutes=30),38.5)]
        data=await self.refresh()
        self.assertEqual(data["next_session"],self.now)
        self.assertEqual(data["upcoming_start"],later)
        self.observer.session_store.state=replace(self.observer.session_store.state,paused=True)
        self.assertIsNone((await self.refresh(30))["upcoming_start"])

    async def test_named_booking_edit_rejects_stale_schedule_revision(self):
        self.entry.options["schedule_revision"]=3
        t=self.now.timestamp()+7200
        await self.observer._session_command_locked("ready_by",0,id="once:test",start=t,target=38)
        before=self.observer.session_store.state
        with self.assertRaisesRegex(ValueError,"Stale schedule revision"):
            await self.observer._session_command_locked("edit_booking",before.revision,
                schedule_revision=2,id="once:test",start=t+1800,minutes=45,target=39)
        self.assertEqual(self.observer.session_store.state,before)
        await self.observer._session_command_locked("edit_booking",before.revision,
            schedule_revision=3,id="once:test",start=t+1800,minutes=45,target=39)
        self.assertEqual(self.observer.session_store.state.bookings[0].target,39)
        self.hass.services.async_call.assert_not_awaited()

    async def test_observer_reports_light_packets_without_sending_light_actions(self):
        self.client.raw.update(light1=True,light2=False)
        result=await self.refresh()
        self.assertIs(result["spa_physical_light1"],True)
        self.assertIs(result["spa_physical_light2"],False)
        self.client.raw.update(light1=None,light2="on")
        result=await self.refresh(30)
        self.assertIsNone(result["spa_physical_light1"])
        self.assertIsNone(result["spa_physical_light2"])
        self.hass.services.async_call.assert_not_awaited()

    async def test_shutdown_drains_accepted_save_and_rejects_new_requests(self):
        entered,release=asyncio.Event(),asyncio.Event()
        original=self.observer.session_store.storage.async_save
        async def delayed_save(data):
            entered.set()
            await release.wait()
            await original(data)
        self.observer.session_store.storage.async_save=delayed_save
        self.observer.async_request_refresh=AsyncMock()
        command=asyncio.create_task(self.observer.session_command("pause",0))
        await entered.wait()
        shutdown=asyncio.create_task(self.observer.async_shutdown())
        await asyncio.sleep(0)
        self.assertTrue(self.observer.closed)
        self.assertTrue(self.observer.shutdown_requested)
        self.assertFalse(shutdown.done())
        with self.assertRaisesRegex(ValueError,"unloading"):
            await self.observer.session_command("resume",0)
        with self.assertRaisesRegex(ValueError,"unloading"):
            await self.observer._async_update_data()
        self.assertIsNone(await self.observer.current_target_program())
        release.set()
        await asyncio.gather(command,shutdown)
        self.assertTrue(self.observer.session_store.state.paused)
        self.assertEqual(self.observer.session_store.state.revision,1)
        self.observer.async_request_refresh.assert_not_awaited()
        self.hass.services.async_call.assert_not_awaited()

    async def test_waiting_session_command_cannot_commit_after_retirement(self):
        await self.observer.mutation_lock.acquire()
        task=asyncio.create_task(self.observer.session_command("pause",0))
        await asyncio.sleep(0)
        shutdown=asyncio.create_task(self.observer.async_shutdown())
        await asyncio.sleep(0)
        self.assertFalse(shutdown.done())
        self.observer.mutation_lock.release()
        with self.assertRaisesRegex(ValueError,"unloading"):
            await task
        await shutdown
        self.assertFalse(self.observer.session_store.state.paused)
        self.assertEqual(self.observer.session_store.state.revision,0)
        self.assertEqual(self.hass.storage,{})

    async def test_shutdown_waits_for_refresh_without_leaving_a_usable_program(self):
        entered,release=asyncio.Event(),asyncio.Event()
        frames=self.observer.spa_frames
        class DelayedFrames:
            async def __call__(inner):
                entered.set()
                await release.wait()
                return await frames()
            def connection_diagnostics(inner):
                return frames.connection_diagnostics()
        self.observer.spa_frames=DelayedFrames()
        refresh=asyncio.create_task(self.observer._async_update_data())
        await entered.wait()
        shutdown=asyncio.create_task(self.observer.async_shutdown())
        await asyncio.sleep(0)
        self.assertFalse(shutdown.done())
        release.set()
        await asyncio.gather(refresh,shutdown)
        self.assertIsNone(await self.observer.current_target_program())
        self.hass.services.async_call.assert_not_awaited()

    async def test_failed_operation_releases_shutdown_waiter(self):
        self.observer.session_store.storage.async_save=AsyncMock(side_effect=OSError("disk"))
        with self.assertRaises(OSError):
            await self.observer.session_command("pause",0)
        await asyncio.wait_for(self.observer.async_shutdown(),1)
        self.assertTrue(self.observer.closed)

    async def test_queued_schedule_and_maintenance_cannot_mutate_retired_observer(self):
        for method,kwargs in ((self.observer.schedule_edit,{
                "scope":"week","day":0,"index":0,"patch":{"enabled":True},"revision":0}),
                (self.observer.maintenance_command,{"command":"record","revision":0,"confirm":True,"kind":"chlorine"})):
            with self.subTest(method=method.__name__):
                self.observer.closed=False
                await self.observer.mutation_lock.acquire()
                task=asyncio.create_task(method(**kwargs))
                await asyncio.sleep(0)
                self.observer.begin_shutdown()
                self.observer.mutation_lock.release()
                with self.assertRaisesRegex(ValueError,"unloading"):
                    await task
        self.assertEqual(self.hass.storage,{})

    async def test_passive_sampling_captures_delayed_report_without_planner_or_commands(self):
        self.observer.calibration.episodes=[Episode(38,37,10,4,False,"closed")]*3+[
            Episode(35,37,10,1,True,"closed")]*3
        self.client.raw.update(heating=False,native_mode="ready",pump1="Off",pump2="Off",circulation=False,water=None)
        await self.refresh(0)
        # A settled circulation burst starts and ends between planner refreshes.
        # Water becomes numeric after the off edge; the cache reader sees it.
        for t in range(5,76,5):
            self.mono=100+t
            self.client.raw.update(sequence=t+1,received=self.mono,
                circulation=t<65,water=37 if t>=70 else None)
            await self.observer._sample_passively(None)
        self.assertEqual(self.observer._passive_polls,15)
        self.assertEqual(self.observer.cooling_estimate.anchor[0],170)
        result=await self.refresh(90)
        self.assertEqual(result["spa_water_sampling"],"idle_report_unverified")
        self.assertTrue(result["spa_water_report_may_be_held"])
        self.assertEqual(result["estimated_water_age"],20)
        self.assertEqual(result["spa_passive_polls"],15)
        self.assertEqual(self.observer.collector.samples,[])
        self.hass.services.async_call.assert_not_awaited()

    async def test_passive_sampling_is_retired_and_does_not_publish_after_unload(self):
        from unittest.mock import Mock
        remove=Mock()
        self.observer._passive_unsubscribe=remove
        entered,resume=asyncio.Event(),asyncio.Event()
        async def delayed():
            entered.set()
            await resume.wait()
            return None
        self.observer._passive_frames=delayed
        poll=asyncio.create_task(self.observer._sample_passively(None))
        await entered.wait()
        shutdown=asyncio.create_task(self.observer.async_shutdown())
        await asyncio.sleep(0)
        self.assertTrue(self.observer.closed)
        self.assertFalse(shutdown.done())
        remove.assert_called_once()
        resume.set()
        await asyncio.gather(poll,shutdown)
        await self.observer._sample_passively(None)
        self.assertEqual(self.observer._passive_polls,0)
        self.hass.services.async_call.assert_not_awaited()

    async def test_passive_sampler_does_not_refit_unchanged_episode_list(self):
        original=self.observer.calibration.model
        from unittest.mock import Mock
        self.observer.calibration.model=Mock(side_effect=original)
        await self.observer._sample_passively(None)
        await self.observer._sample_passively(None)
        self.observer.calibration.model.assert_called_once()
        self.observer.calibration.episodes=list(self.observer.calibration.episodes)
        await self.observer._sample_passively(None)
        self.assertEqual(self.observer.calibration.model.call_count,2)
        self.hass.services.async_call.assert_not_awaited()

    async def test_native_preview_and_benchmark_do_not_change_existing_program_or_write(self):
        self.client.raw.update(water=None,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        # Configure a comparison only. No booking and no legacy control input.
        self.entry.options["legacy_target_entity"]="sensor.old"
        self.observer.loaded_runtime_options=self.module.runtime_options(self.entry.options)
        self.hass.states["sensor.old"]=SimpleNamespace(state="34.1",attributes={"unit_of_measurement":"°C"})
        result=await self.refresh()
        self.assertEqual(result["native_schedule_target"],28)
        self.assertEqual(result["legacy_target"],34.1)
        self.assertEqual(result["native_legacy_difference"],-6)
        self.hass.states["sensor.old"].state="40"
        result=await self.refresh(30)
        self.assertEqual(result["native_schedule_target"],28)
        self.assertEqual(result["native_legacy_difference"],-12)
        self.hass.services.async_call.assert_not_awaited()

    async def test_friday_native_waits_for_booking_after_midnight_and_reconnect(self):
        # Friday evening is the only enabled slot on this date.
        self.entry.options.update(schedule=default_settings(38.5), control_strategy="native",
                                  octopus_repeating=True,
                                  octopus_today_rates="event.octopus_energy_electricity_example_current_day_rates")
        self.hass.config.time_zone="Europe/London"
        self.observer=self.module.Observer(self.hass,self.entry)
        self.client.raw.update(water=None,heating=False,native_mode="ready",
                               pump1="Off",pump2="Off",circulation=False)
        async def step(hour,minute,before):
            self.now=datetime(2026,12,18,hour,minute,tzinfo=timezone.utc)
            self.mono+=30
            self.climate.attributes["temperature"]=before
            self.client.raw.update(sequence=self.client.raw["sequence"]+1,
                                   received=self.mono,target=before)
            return await self.observer._async_update_data()

        # Repeating tariff configured. The day event has not refreshed yet.
        result=await step(0,30,28)
        self.assertEqual(result["rate_source"],"native_unavailable")
        self.assertEqual(self.observer.target_program.target,28)
        self.assertEqual(result["native_schedule_reason"],"standby")
        self.assertIsNone(result["native_overnight_finish"])
        self.assertEqual(result["next_session"].hour,19)
        due=result["native_schedule_start"]
        self.assertGreater(due,self.now.replace(hour=5,minute=30))
        self.assertLess(due,result["next_session"])

        self.client.raw["connected"]=False
        await step(3,2,28)
        self.assertIsNone(self.observer.target_program)
        self.client.raw["connected"]=True
        for hour,minute in ((4,2),(5,30)):
            result=await step(hour,minute,28)
            self.assertEqual(self.observer.target_program.target,28)
            self.assertIsNone(result["native_overnight_finish"])
            self.assertEqual(result["native_schedule_reason"],"standby")

        result=await step(18,59,28)
        self.assertEqual(self.observer.target_program.target,38.5)
        self.assertEqual(self.observer.target_program.reason,"planned_preheat")
        self.hass.services.async_call.assert_not_awaited()
