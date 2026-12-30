"""Read-only observer; deliberately contains no actuator."""
import asyncio
import logging
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from math import isfinite
from time import monotonic

from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .activity import Activity, classify, observed_profile
from .activity_inputs import read_signals, normalize_lid
from .door_lid_usage import DoorLidUsage
from .automatic_evidence import AutomaticEvidence, read_evidence
from .calibration_store import Calibration
from .commissioning import readiness
from .cooling_estimate import CoolingEstimate
from .economic_blocks import EconomicBlocks
from .episode_collection import Collector
from .learning import planning_gain, planning_net_rate
from .forecast_inputs import ForecastInputs
from .gesture_observation import GestureObservation
from .ha_source import thermostat_error
from .ha_spa_frames import create_frame_provider
from .heater_activity import has_action, heater_activity, native_action_version
from .hysteresis_store import HysteresisStore
from .maintenance import MaintenanceLog
from .measurement_opportunity import preview as measurement_opportunities
from .native_schedule import (
    NativeSchedule,
    compare_legacy,
    legacy_source,
    legacy_target,
)
from .observation_cycle import ObservationCycle
from .observation_inputs import LearningInputs, grid_conditions
from .octopus_rates import read_octopus, repeating_rates, repeating_window_fallback
from .physical_observation import LastPacketWater, observe
from .policy import Context, decide
from .pulse_shadow import PulseShadow
from .schedule_edit import edit, validate_live
from .schedule_settings import default_settings, expand, validate_settings
from .session_bridge import bookings, occurrences
from .session_readiness import SessionReadiness
from .session_state import effective, temporary_flags
from .session_store import SessionStore
from .shadow_audit_store import ShadowAuditStore
from .shadow_control import ShadowStability, shadow
from .source_config import measured_power, outside_temperature, runtime_options, source_config
from .target_program import TargetProgram, build_native_program, build_program
from .usage_store import UsageStore
from .usage_tracker import Advice, UsageTracker
from .validation_store import ValidationStore
from .version import VERSION
from .water_sampling import WaterSampling

_LOGGER = logging.getLogger(__name__)

def numeric(value):
    try:
        value=float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None

class Observer(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name="Hot Tub Manager", config_entry=entry,
                         update_interval=timedelta(seconds=30))
        self.entry=entry
        self.closed=False
        self._operations=0
        self._operations_drained=asyncio.Event()
        self._operations_drained.set()
        self.target_program=None
        self._observation_lock=asyncio.Lock()
        self._observation_cycle=ObservationCycle()
        self._refresh_revisions=None
        self._program_source=source_config(entry)["thermostat"]
        self.last_packet_water=LastPacketWater()
        self.native_heater_action_seen=False
        self.cooling_estimate=CoolingEstimate()
        self.water_sampling=WaterSampling()
        self.native_schedule=NativeSchedule()
        self.session_readiness=SessionReadiness()
        self._passive_frames=create_frame_provider(hass,source_config(entry)['thermostat'])
        self._passive_unsubscribe=None
        self._passive_busy=False
        self._passive_polls=0
        self._passive_model=None
        self._passive_model_episodes=None
        self.telegram_planner=None
        self.telegram_setup_status="disabled"
        self.loaded_runtime_options=runtime_options(entry.options)
        self.spa_frames=create_frame_provider(hass,source_config(entry)['thermostat'])
        self.mutation_lock=asyncio.Lock()
        self.previously_occupied=False
        self.usage_tracker=UsageTracker()
        bindings=entry.options.get("activity_bindings",{})
        self._usage_door=bindings.get("conservatory_door")
        self._usage_lid=bindings.get("lid")
        self.door_lid_usage=DoorLidUsage() if self._usage_door and self._usage_lid else None
        self._usage_unsubscribe=None
        self.automatic_evidence=AutomaticEvidence()
        self.usage_store=UsageStore(hass,entry.entry_id)
        self.collector=Collector()
        self.shadow_audit=ShadowAuditStore(hass,entry.entry_id)
        benchmark=entry.options.get("legacy_target_entity")
        self.legacy_audit=(ShadowAuditStore(hass,entry.entry_id,suffix="legacy_comparison.full_target."+sha256(benchmark.encode()).hexdigest()[:16])
                           if legacy_source(benchmark) else None)
        self.shadow_stability=ShadowStability()
        self.economic_blocks=EconomicBlocks()
        self.pulse_shadow=PulseShadow()
        self.gesture_observation=GestureObservation()
        self.validator=ValidationStore(hass,entry.entry_id)
        self.session_store=SessionStore(hass,entry.entry_id)
        self.maintenance=MaintenanceLog(Store(hass,1,f"hottub_manager.{entry.entry_id}.maintenance"))
        self.calibration=Calibration(hass,entry.entry_id)
        self.hysteresis=HysteresisStore(hass,entry.entry_id)
        self.settings=entry.options.get("schedule",default_settings(source_config(entry)["normal_target"]))
        validate_settings(self.settings,source_config(entry)["finish_threshold"],40,hass.config.time_zone)

    def ensure_active(self):
        if self.closed:
            raise ValueError("Hot Tub Manager is unloading; reload before making changes")

    @contextmanager
    def operation(self):
        """Let accepted durable work finish before a replacement loads its stores."""
        self.ensure_active()
        self._operations+=1
        self._operations_drained.clear()
        try:
            yield
        finally:
            self._operations-=1
            if not self._operations:
                self._operations_drained.set()

    def begin_shutdown(self):
        """Revoke new work immediately, before waiting for any optional adapter."""
        self.closed=True
        self.target_program=None
        self._observation_cycle.close()
        if self._usage_unsubscribe is not None:
            unsubscribe,self._usage_unsubscribe=self._usage_unsubscribe,None
            unsubscribe()
        if self._passive_unsubscribe is not None:
            unsubscribe,self._passive_unsubscribe=self._passive_unsubscribe,None
            unsubscribe()

    async def async_shutdown(self):
        self.begin_shutdown()
        await super().async_shutdown()
        await self._operations_drained.wait()

    async def _async_setup(self):
        await self.maintenance.load()
        await self.calibration.load()
        await self.validator.load()
        await self.shadow_audit.load(dt_util.now().timestamp())
        if self.legacy_audit is not None:
            await self.legacy_audit.load(dt_util.now().timestamp())
        await self.hysteresis.load()
        await self.session_store.load()
        await self.usage_store.load()
        if not self.closed and self.door_lid_usage is not None:
            self._track_usage_edges()
        # Read the already-received packet more often, without polling the spa
        # network or recalculating the tariff plan. The normal refresh remains 30s.
        from homeassistant.helpers.event import async_track_time_interval
        if not self.closed and self._passive_unsubscribe is None:
            self._passive_unsubscribe=async_track_time_interval(
                self.hass,self._sample_passively,timedelta(seconds=5))

    def _track_usage_edges(self):
        """Capture even short door openings and lid flickers between polls."""
        from homeassistant.core import callback
        from homeassistant.helpers.event import async_track_state_change_event
        tracker=self.door_lid_usage
        lid=self.hass.states.get(self._usage_lid)
        tracker.lid_changed(monotonic(),normalize_lid(lid.state) if lid is not None else None)

        @callback
        def edge(event):
            if self.closed:
                return
            old=event.data.get("old_state")
            new=event.data.get("new_state")
            if event.data["entity_id"]==self._usage_door:
                if old is not None and old.state=="off" and new is not None and new.state=="on":
                    tracker.door_opened(monotonic())
            elif event.data["entity_id"]==self._usage_lid:
                tracker.lid_changed(monotonic(),normalize_lid(new.state) if new is not None else None)

        self._usage_unsubscribe=async_track_state_change_event(
            self.hass,[self._usage_door,self._usage_lid],edge)

    def _water_evidence(self,frame,physical,packet_now,signals,ambient,model):
        physical.update(self.water_sampling.update(frame,physical,packet_now))
        if self.maintenance.water_change_active:
            self.cooling_estimate.reset("water_change")
            return self.cooling_estimate.result("water_change",may_be_held=True)
        return self.cooling_estimate.update(packet_now,frame,physical,signals,ambient,model)

    async def _sample_passively(self,_now):
        """Read-only cache sampling; no actuator, planner or persistent writes."""
        if self.closed or self._passive_busy:
            return
        self._passive_busy=True
        probe=getattr(getattr(self,"controller_owner",None),"measurement_observation",None)
        try:
            with self.operation():
                if self._source_error() or not self._program_configuration_current():
                    if probe is not None:
                        probe.interrupt()
                    self.water_sampling.reset()
                    self.cooling_estimate.reset("configuration_changed")
                    return
                frame=await self._passive_frames()
                if self.closed or self._source_error() or not self._program_configuration_current():
                    if probe is not None:
                        probe.interrupt()
                    return
                packet_now=monotonic()
                config=source_config(self.entry)
                source=self.hass.states.get(config['thermostat'])
                target=numeric(source.attributes.get('temperature')) if source is not None and source.state not in ('unknown','unavailable') else None
                physical=observe(frame,packet_now,target)
                signals=read_signals(self.hass.states,self.entry.options.get('activity_bindings',{}))
                ambient=outside_temperature(self.hass.states,config.get('outside'))
                # Calibration replaces the episode list after a completed save.
                if self._passive_model_episodes is not self.calibration.episodes:
                    self._passive_model=self.calibration.model()
                    self._passive_model_episodes=self.calibration.episodes
                cooling=self._water_evidence(frame,physical,packet_now,signals,ambient,self._passive_model)
                physical["spa_water_report_may_be_held"]=(cooling["spa_water_report_may_be_held"]
                    or physical["spa_sampling_uncertain"])
                self.session_readiness.observe(dt_util.now(),physical)
                if probe is not None:
                    probe.observe(packet_now,frame,physical,quiet=signals.people is False
                                  and signals.lid=="closed" and signals.jets is False)
                self._passive_polls+=1
        except Exception:
            # Optional read-only sampling must not interrupt the main observer.
            # Break continuity rather than assume a missed sample was measured.
            if probe is not None:
                probe.interrupt()
            self.water_sampling.reset()
            self.cooling_estimate.reset("passive_sampling_error")
        finally:
            self._passive_busy=False

    def recurring(self,now):
        config=source_config(self.entry)
        # Two bounded expansions cover yesterday through the full one-off booking horizon.
        from zoneinfo import ZoneInfo
        first=now.astimezone(ZoneInfo(self.hass.config.time_zone)).date()-timedelta(days=1)
        args=(self.hass.config.time_zone,config['finish_threshold'],40)
        return expand(self.settings,first,14,*args)+expand(self.settings,first+timedelta(days=14),3,*args)

    async def telegram_command(self,event,allowed,current):
        with self.operation():
            from .telegram_dispatch import Outcome
            from .telegram_status import status
            async with self.mutation_lock:
                if self.closed or not current() or runtime_options(self.entry.options)!=self.loaded_runtime_options:
                    return Outcome("unauthorized_or_stale"),""
                now=dt_util.now()
                config=source_config(self.entry)
                recurring=bookings(self.recurring(now))
                outcome=await self.session_store.telegram(recurring,event,allowed,now,
                    self.hass.config.time_zone,minimum=config["finish_threshold"],normal_target=config["normal_target"])
                message=status(self.session_store.state,recurring,now,self.hass.config.time_zone,
                    self.data or {},available=self.last_update_success)
                if outcome.status=="accepted":
                    message="Recorded in the planner. Existing heating controls remain in charge.\n"+message
                return outcome,message

    async def maintenance_snapshot(self):
        with self.operation():
            async with self.mutation_lock:
                self.ensure_active()
                return await self.maintenance.snapshot(self.hass.states,self.entry.options,
                    dt_util.now().timestamp(),self.session_store.state.chlorine_added_at)

    async def maintenance_command(self,**data):
        water_command=data.get("command") in ("begin_water_change","finish_water_change")
        with self.operation():
            async with self._observation_lock, self.mutation_lock:
                self.ensure_active()
                if runtime_options(self.entry.options)!=self.loaded_runtime_options:
                    raise ValueError("Maintenance configuration changed; reload the integration")
                result=await self.maintenance.command(self.hass.states,self.entry.options,
                    dt_util.now().timestamp(),self.session_store.state.chlorine_added_at,**data)
                if water_command:
                    self.target_program=None
                    self.collector.reset()
                    self.water_sampling.reset()
                    self.cooling_estimate.reset("water_change")
                    self.native_schedule=NativeSchedule()
                    self.usage_tracker=UsageTracker()
                    self.previously_occupied=False
                    if self.door_lid_usage is not None:
                        self.door_lid_usage.reset()
                    await self.validator.observe(None,source="unavailable")
            if water_command and not self.closed:
                await self.async_request_refresh()
            return result

    async def schedule_edit(self,scope,day,index,patch,revision):
        with self.operation():
            async with self.mutation_lock:
                self.ensure_active()
                options=dict(self.entry.options)
                if revision!=options.get("schedule_revision",0):
                    raise ValueError("Stale schedule revision")
                now=dt_util.now()
                minimum=source_config(self.entry)["finish_threshold"]
                zone=self.hass.config.time_zone
                updated=edit(self.settings,scope,day,index,patch,minimum,40,zone,now=now)
                validate_live(updated,self.session_store.state,now,zone,minimum,40)
                # No await between revision check and options update.
                self.hass.config_entries.async_update_entry(self.entry,options={**options,"schedule":updated,"schedule_revision":revision+1})
                self.settings=updated
            if not self.closed:
                await self.async_request_refresh()

    async def session_command(self,command,revision,**args):
        with self.operation():
            async with self.mutation_lock:
                await self._session_command_locked(command,revision,**args)
            if not self.closed:
                await self.async_request_refresh()

    async def _session_command_locked(self,command,revision,*,schedule_revision=None,**args):
        self.ensure_active()
        if (schedule_revision is not None and (type(schedule_revision) is not int
                or schedule_revision!=self.entry.options.get("schedule_revision",0))):
            raise ValueError("Stale schedule revision; refresh the planner")
        now=dt_util.now()
        if 'target' in args and not source_config(self.entry)['finish_threshold']<=args['target']<=40:
            raise ValueError('Target outside configured session range')
        await self.session_store.command(command,now.timestamp(),bookings(self.recurring(now)),revision,**args)

    async def _automatic_adjust(self,now,physical):
        # Re-evaluate under the same mutation lock as user commands.
        async with self.mutation_lock:
            if self.closed:
                return
            options=self.entry.options
            state=self.session_store.state
            recurring=bookings(self.recurring(now))
            active=next((b for b in effective(state,recurring,now.timestamp()) if b.start<=now.timestamp()<b.end),None)
            conditions = grid_conditions(self.hass.states, options, now)
            physical_clear=(physical.get("spa_status")=="fresh_high_range"
                            and physical.get("spa_target_agreement")=="match"
                            and physical.get("spa_native_mode")=="ready")
            blocked = not physical_clear or state.paused or not conditions.clear or self.maintenance.water_change_active
            evidence=read_evidence(self.hass.states,options.get("activity_bindings",{}),now,
                                   physical_pumps=(physical.get("spa_physical_pump1"),physical.get("spa_physical_pump2")),
                                   atomic_bindings=options.get("activity_evidence_bindings",{}))
            command=self.automatic_evidence.update(now,active,evidence,blocked)
            if not command or options.get(command) is not True:
                return
            try:
                await self.session_store.command(command,now.timestamp(),recurring,state.revision,
                    enabled=True,fresh=True,blocked=False,id=active.id,
                    occupied=evidence.occupied,confirmed_finish=evidence.finished)
            except (ValueError,RuntimeError,OSError):
                # Cap reached, conflicting booking or uncertain storage: retain existing plan.
                return

    def _source_error(self):
        return thermostat_error(self.hass, self._program_source, self.entry.unique_id)

    def _program_configuration_current(self):
        return (source_config(self.entry)["thermostat"]==self._program_source
                and runtime_options(self.entry.options)==self.loaded_runtime_options
                and self.entry.options.get("schedule",self.settings)==self.settings)

    def _target_program_inputs_current(self,p):
        """Check a completed calculation before publishing its cycle."""
        if (self.closed or self.maintenance.water_change_active or self.session_store.save_uncertain or not isinstance(p,TargetProgram)
                or p!=self.target_program or not p.usable(monotonic())
                or p.source!=self._program_source
                or self.entry.options.get("schedule_revision",0)!=p.schedule_revision
                or self.session_store.state.revision!=p.session_revision
                or self._source_error() or not self._program_configuration_current()):
            return False
        return True

    def target_program_snapshot(self):
        """Describe completed work or a bounded refresh without reusing old work."""
        snapshot=self._observation_cycle.snapshot(self._program_source,monotonic())
        if self.closed:
            return replace(snapshot,status="closed")
        if self.maintenance.water_change_active:
            return replace(snapshot,status="water_change")
        if self.session_store.save_uncertain:
            return replace(snapshot,status="storage_uncertain")
        if not self._program_configuration_current():
            return replace(snapshot,status="configuration_changed")
        if self._source_error():
            return replace(snapshot,status="source_unavailable")
        if snapshot.status=="refreshing":
            revisions=(self.entry.options.get("schedule_revision",0),self.session_store.state.revision)
            if revisions!=self._refresh_revisions:
                return replace(snapshot,status="configuration_changed")
        if snapshot.status=="ready":
            if not self._target_program_inputs_current(self.target_program):
                return replace(snapshot,status="unavailable")
            return replace(snapshot,program=self.target_program)
        return snapshot

    def target_program_is_current(self,p):
        """Synchronous final-boundary check; refreshing never permits a write."""
        snapshot=self.target_program_snapshot()
        return snapshot.status=="ready" and snapshot.program is not None and snapshot.program==p

    async def current_target_program(self):
        """No stale program survives a session edit or a source option change."""
        p=self.target_program
        return p if self.target_program_is_current(p) else None

    async def _async_update_data(self):
        with self.operation():
            async with self._observation_lock:
                # A refresh queued before retirement must not start afterwards.
                self.ensure_active()
                self.target_program=None
                generation=self._observation_cycle.begin(monotonic())
                self._refresh_revisions=(self.entry.options.get("schedule_revision",0),
                                         self.session_store.state.revision)
                try:
                    result=await self._observe()
                    if not self._observation_cycle.complete(generation,monotonic(),
                            self._target_program_inputs_current(self.target_program)):
                        self.target_program=None
                        if result["target_program_status"]=="candidate":
                            result["target_program_status"]=self._observation_cycle.status
                    return result
                except BaseException:
                    self.target_program=None
                    self._observation_cycle.fail(generation)
                    raise

    async def _learn(self, inputs: LearningInputs, prior_model):
        """Validate against the previous model before storing a new episode."""
        sample = inputs.sample()
        reading, endpoint_cooling = inputs.validation(sample)
        episode = self.collector.push(sample)
        if (
            self.collector.quarantine_until is not None
            and inputs.timestamp < self.collector.quarantine_until
        ):
            reading = None
        await self.validator.observe(
            reading,
            prior_model["loss"],
            prior_model["gain"],
            source=inputs.physical["spa_thermal_source"],
            allow_unmeasured_cooling=endpoint_cooling,
        )
        if episode is not None:
            await self.calibration.add(episode)
        return self.calibration.model()

    async def _read_thermostat(self, config):
        """Prefer packet evidence and keep legacy heater semantics opt-in."""
        source = self.hass.states.get(config["thermostat"])
        water = numeric(source.attributes.get("current_temperature"))
        requested = numeric(source.attributes.get("temperature"))
        frame = await self.spa_frames()
        if self._source_error():
            raise UpdateFailed("Thermostat changed during observation")
        packet_now = monotonic()
        physical = observe(frame, packet_now, requested)
        if (
            physical.get("spa_status") != "fresh_high_range"
            or physical.get("spa_target_agreement") != "match"
            or physical.get("spa_native_mode") != "ready"
        ):
            self._observation_cycle.fail(self._observation_cycle.generation, "source_unavailable")
        physical.update(self.last_packet_water.update(frame, packet_now, physical))
        if physical["spa_thermal_source"] == "packet":
            water = physical["spa_physical_water"]
        physical["spa_connection"] = self.spa_frames.connection_diagnostics()
        # Do not reinterpret Ready as heating if an action or version temporarily disappears.
        self.native_heater_action_seen = (
            self.native_heater_action_seen
            or has_action(source)
            or native_action_version(physical["spa_connection"].get("client_version"))
        )
        heating = heater_activity(
            source,
            allow_legacy=config.get("learn_from_mode", False) and not self.native_heater_action_seen,
        )
        if physical["spa_thermal_source"] == "packet":
            heating = physical["spa_physical_heating"]
        return frame, packet_now, physical, water, requested, heating

    async def _usage(self, now, session_state, active_booking, signals, activity, grid_blocked, inference=None):
        """Update session history and detect transitions between occupied and idle."""
        # Include recently ended bookings for advisory extensions only.
        all_bookings = {b.id: b for b in bookings(self.recurring(now))}
        all_bookings.update({b.id: b for b in session_state.bookings})
        recent = max(
            (
                b
                for b in all_bookings.values()
                if b.start <= now.timestamp() < b.end + 1800 and b.id not in session_state.cancelled
            ),
            key=lambda b: b.end,
            default=None,
        )
        next_start = min(
            (
                b.start
                for b in all_bookings.values()
                if b.start > now.timestamp() and b.id not in session_state.cancelled
            ),
            default=None,
        )
        usage = self.usage_tracker.update(
            now.timestamp(),
            signals,
            active_booking or recent,
            blocked=grid_blocked,
            paused=session_state.paused,
            next_start=next_start,
            inference=inference,
        )
        if usage.completed is not None:
            await self.usage_store.add(usage.completed)
        usage_summary = self.usage_store.summary(now.timestamp(), self.hass.config.time_zone)
        if activity == Activity.OCCUPIED:
            self.previously_occupied = True
        elif activity == Activity.POSSIBLY_FINISHED:
            self.previously_occupied = False
        return usage, usage_summary

    def _publish_program(
        self,
        *,
        strategy,
        observed,
        schedule_revision,
        session_revision,
        session,
        active,
        physical,
        native,
        hypothetical,
        advice,
    ):
        """Recheck source and input revisions before exposing a completed plan."""
        if self.maintenance.water_change_active:
            self.target_program=None
            return "water_change", "water_change"
        selected = active or session
        program_args = dict(
            source=self._program_source,
            observed=observed,
            now=monotonic(),
            schedule_revision=schedule_revision,
            session_revision=session_revision,
            booking=selected.id if selected else None,
        )
        native_program, native_status = build_native_program(
            native, physical, **program_args, booking_target=selected.target if selected else None
        )
        if strategy == "native":
            program, program_status = native_program, native_status
        elif strategy == "optimized":
            program, program_status = build_program(
                hypothetical,
                physical,
                **program_args,
                active_target=active.target if active else None,
                advice=advice,
            )
        else:
            program, program_status = None, "invalid_strategy"
        self.target_program = program
        if program is not None and not self._target_program_inputs_current(program):
            self.target_program = None
            program_status = "configuration_changed"
        return native_status, program_status

    async def _observe(self):
        """Read, qualify, learn, and build a plan without writing to the spa."""
        if self.maintenance.uncertain:
            await self.maintenance.load()
            self.collector.reset()
            self.water_sampling.reset()
            self.cooling_estimate.reset("maintenance_storage_recovered")
        if source_config(self.entry)["thermostat"] != self._program_source or self._source_error():
            self.collector.reset()
            raise UpdateFailed("Original Celsius thermostat unavailable or replaced")
        if self.telegram_planner is not None:
            self.telegram_planner.reconcile()
        program_observed = monotonic()
        config = source_config(self.entry)
        frame, packet_now, physical, water, requested, heating = await self._read_thermostat(config)
        ambient = outside_temperature(self.hass.states, config.get("outside"))
        # Update both sampling trackers before the first subsequent await; a
        # timer tick must never make this refresh process an older frame twice.
        signals = read_signals(self.hass.states, self.entry.options.get("activity_bindings", {}))
        inference = self.door_lid_usage.update(monotonic(),signals) if self.door_lid_usage is not None else None
        maintenance_active=self.maintenance.water_change_active
        prior_model = self.calibration.model()
        self._passive_model = prior_model
        self._passive_model_episodes = self.calibration.episodes
        cooling = self._water_evidence(frame, physical, packet_now, signals, ambient, prior_model)
        physical["spa_passive_polls"] = self._passive_polls
        now = dt_util.now()
        gesture_status = self.gesture_observation.update(
            now.timestamp(), physical, finish_threshold=config["finish_threshold"]
        )
        await self._automatic_adjust(now, physical)
        session_state = self.session_store.state
        program_schedule_revision = self.entry.options.get("schedule_revision", 0)
        self._refresh_revisions = (program_schedule_revision, session_state.revision)
        upcoming = () if session_state.paused else occurrences(session_state, self.recurring(now), now)
        session = upcoming[0] if upcoming else None
        activity = classify(signals, self.previously_occupied)
        held_water = cooling["spa_water_report_may_be_held"] or physical["spa_sampling_uncertain"]
        cooling["spa_water_report_may_be_held"] = held_water
        physical["spa_water_report_may_be_held"] = held_water
        session_readiness = self.session_readiness.update(now, None if maintenance_active else session, physical)
        reported_water = water
        if held_water:
            water = None
        measured_kw=measured_power(self.hass.states,self.entry.options.get("heater_power_entity"),now)
        inputs = LearningInputs(
            now.timestamp(),
            frame,
            physical,
            signals,
            water,
            ambient,
            heating,
            config.get("learn_from_mode") is True and not maintenance_active,
            refill=(water is not None and water<28 and self.maintenance.recent_refill(now.timestamp())),
            power_kw=measured_kw,
        )
        native_blocked = inputs.native_blocked or maintenance_active
        model = await self._learn(inputs, prior_model)
        options = self.entry.options
        conditions = grid_conditions(self.hass.states, options, now)
        grid, feed = conditions.grid, conditions.feed
        planning_events, event_down = conditions.planning_events, conditions.event_down
        grid_blocked = conditions.blocked
        planning_blocked = grid_blocked or native_blocked
        await self.hysteresis.observe(
            inputs.switching(conditions.clear), source=physical["spa_thermal_source"]
        )
        await self.hysteresis.observe_candidate(inputs.candidate(conditions.clear))
        blocking_reason = conditions.blocking_reason(
            now, physical["spa_native_mode"] if native_blocked else None
        )
        eligible = conditions.clear and not native_blocked and inputs.quiet and inputs.matched
        cheap, standard = grid.cheap, grid.standard
        if options.get("octopus_repeating"):
            native_rates, rate_source, cheap, standard = repeating_rates(
                self.hass.states, options, now, self.hass.config.time_zone
            )
        else:
            native_rates, rate_source = read_octopus(self.hass.states, options, now)
        power = numeric(options.get("heater_power"))
        forecast = ForecastInputs(
            now=now,
            upcoming=upcoming,
            zone=self.hass.config.time_zone,
            net_rate=planning_net_rate(config["net_rate"],model,ambient,session.target if session else 40),
            observation=inputs,
            model=model,
            power=power,
            cheap=cheap,
            standard=standard,
            rate_source=rate_source,
            native_rates=native_rates,
            events=planning_events,
        )
        # Reuse only a continuous, still eligible observer commitment.
        last = self.economic_blocks.last
        continuous = last is not None and 0 < now.timestamp() - last <= 90
        committed = (
            self.economic_blocks.block if continuous and eligible and not session_state.paused else None
        )
        advice = await forecast.advice(
            self.hass.async_add_executor_job,
            grid_blocked=grid_blocked or maintenance_active,
            switching=self.hysteresis.summary(),
            committed=committed,
        )
        active = next((s for s in upcoming if s.start <= now < s.end), None)
        active_booking = bookings([active])[0] if active else None
        pulse, boost = temporary_flags(
            session_state,
            active_booking,
            now.timestamp(),
            occupied=activity == Activity.OCCUPIED,
            blocked=planning_blocked,
        )
        decision = decide(
            Context(
                maintenance=native_blocked,
                available=not conditions.feed_unknown
                and "unknown" not in (grid.power_down, grid.outage),
                power_down=grid.power_down == "active" or event_down,
                outage=grid.outage == "active",
                paused=session_state.paused,
                active_target=active.target if active else None,
                pulse=pulse,
                boost=boost,
                occupied=activity == Activity.OCCUPIED,
            )
        )
        if maintenance_active:
            advice = {"status": "water_change", "target": None, "cost": None, "heat_start": None}
        elif session_state.paused:
            advice = {"status": "paused", "target": None, "cost": None, "heat_start": None}
        can_preheat = eligible and not session_state.paused and active is None
        economic_target = self.economic_blocks.update(
            now,
            advice,
            water,
            session.id if session else None,
            session.target if session else None,
            session_start=session.start if session else None,
            events=planning_events,
            eligible=can_preheat,
        )
        if advice.get("status") == "fallback":
            economic_target = advice["target"] if can_preheat else None
        scheduled_pulse = self.pulse_shadow.update(
            now, session, active=active is not None, paused=session_state.paused, eligible=eligible
        )
        hypothetical = shadow(
            now,
            physical=physical,
            grid=grid,
            feed=feed,
            event_down=event_down,
            paused=session_state.paused,
            active_target=active.target if active else None,
            advice=advice,
            water=water,
            session_target=session.target if session else None,
            occupied=activity == Activity.OCCUPIED,
            pulse=pulse,
            boost=boost,
            native_down_configured=bool(options.get("octopus_power_down_events")),
            economic_target=economic_target,
            use_blocks=True,
            scheduled_pulse=scheduled_pulse,
        )
        # Independent time-based schedule, evaluated even while the advanced
        # optimizer is blocked. Neither this preview nor the benchmark writes.
        validation_summary = self.validator.summary()
        native, native_timing = self.native_schedule.update(
            now,
            ambient=ambient,
            model=model,
            quiet=(signals.lid == "closed" and signals.people is False and signals.jets is False
                   and physical.get("spa_physical_pump1") == "Off"
                   and physical.get("spa_physical_pump2") == "Off"),
            session=session,
            physical=physical,
            cooling=cooling,
            grid=grid,
            feed=feed,
            event_down=event_down,
            paused=session_state.paused or maintenance_active,
            net_rate=forecast.net_rate,
            configured_rate=config["net_rate"],
            validation_ok=validation_summary["validation_status"]=="within_provisional_limits",
            zone=self.hass.config.time_zone,
            events=planning_events,
            cheap_rate=cheap,
            rates=native_rates,
            fixed_window=(
                rate_source == "native_unavailable"
                and repeating_window_fallback(self.hass.states, options, now)
            ) or (
                rate_source == "not_configured" and cheap is not None
                and standard is not None and cheap < standard
            ),
            native_down_configured=bool(options.get("octopus_power_down_events")),
        )
        # Read-only measurement opportunities; never delay or change the native program.
        measurement_evidence = read_evidence(
            self.hass.states,
            options.get("activity_bindings", {}),
            now,
            physical_pumps=(physical.get("spa_physical_pump1"), physical.get("spa_physical_pump2")),
            atomic_bindings=options.get("activity_evidence_bindings", {}),
        )
        measurement_preview = measurement_opportunities(
            now,
            session,
            physical,
            native_timing,
            paused=session_state.paused,
            grid_clear=conditions.clear,
            quiet=measurement_evidence.finished
            and measurement_evidence.people_sample is not None
            and measurement_evidence.lid_sample is not None,
            prior_at=self.session_readiness.before[0]
            if self.session_readiness.before is not None
            else None,
        )
        evening = forecast.evening(
            cooling,
            blocked=planning_blocked or session_state.paused,
            outage_clear=grid.outage == "clear",
        )
        legacy, legacy_status = legacy_target(self.hass.states, options.get("legacy_target_entity"))
        compared, benchmark = compare_legacy(native, legacy, legacy_status)
        if self.legacy_audit is not None:
            await self.legacy_audit.observe(
                now.timestamp(), compared, {"spa_physical_target": benchmark["legacy_rounded_target"]}
            )
            comparison_audit = self.legacy_audit.summary(now.timestamp())
            benchmark.update(
                native_legacy_compared_minutes=round(
                    comparison_audit["shadow_match_minutes"] + comparison_audit["shadow_change_minutes"],
                    1,
                ),
                native_legacy_mean_difference=comparison_audit["shadow_mean_difference"],
                native_legacy_max_difference=comparison_audit["shadow_max_difference"],
            )
        # Fixed-boundary intent already stabilizes economic decisions; do not delay safety or session decisions.
        await self.shadow_audit.observe(now.timestamp(), hypothetical, physical)
        audit = self.shadow_audit.summary(now.timestamp())
        commissioning = readiness(
            self.validator.summary(),
            audit,
            physical,
            grid,
            feed,
            event_down,
            bool(options.get("octopus_power_down_events")),
            advice["status"],
            self.hysteresis.summary(),
            maintenance_forecast=advice.get("maintenance_forecast"),
        )
        display = await forecast.display(
            self.hass.async_add_executor_job,
            advice,
            blocked=planning_blocked or session_state.paused,
            lower=cooling.get("estimated_water_low"),
        )
        if maintenance_active:
            self.usage_tracker=UsageTracker()
            self.previously_occupied=False
            if self.door_lid_usage is not None:
                self.door_lid_usage.reset()
            usage=Advice("water_change")
            usage_summary=self.usage_store.summary(now.timestamp(),self.hass.config.time_zone)
        else:
            usage, usage_summary = await self._usage(
                now, session_state, active_booking, signals, activity, grid_blocked, inference
            )
        strategy = options.get("control_strategy", "optimized")
        native_status, program_status = self._publish_program(
            strategy=strategy,
            observed=program_observed,
            schedule_revision=program_schedule_revision,
            session_revision=session_state.revision,
            session=session,
            active=active,
            physical=physical,
            native=native,
            hypothetical=hypothetical,
            advice=advice,
        )
        probe = getattr(getattr(self, "controller_owner", None), "measurement_observation", None)
        measurement = (
            probe.summary(monotonic())
            if probe is not None
            else {"measurement_observation_status": "not_tested"}
        )
        return {
            **physical,
            **cooling,
            **benchmark,
            **native_timing,
            **evening,
            **session_readiness,
            **measurement,
            **measurement_preview,
            "control_strategy": strategy,
            "native_program_status": native_status,
            "native_schedule_target": native.target,
            "native_schedule_reason": native.reason,
            "native_schedule_comparison": native.comparison,
            **display,
            "target_program_status": program_status,
            "scheduled_pulse_shadow": "active" if scheduled_pulse else "inactive",
            "gesture_observation": gesture_status,
            **self.hysteresis.summary(),
            **validation_summary,
            **audit,
            **commissioning,
            "integration_version": VERSION,
            "expected_card_version": VERSION,
            "shadow_target": hypothetical.target,
            "shadow_reason": hypothetical.reason,
            "shadow_comparison": hypothetical.comparison,
            "forecast_blocking_reason": "water_change" if maintenance_active else blocking_reason,
            "stored_calibration_count": len(self.calibration.episodes),
            "calibration_profile": inputs.profile,
            "event_feed_status": feed.status,
            "confirmed_event_count": len(feed.events),
            "usage_count": usage_summary["count"],
            "usage_total_minutes": usage_summary["minutes"],
            "usage_inferred_count": usage_summary["inferred_count"],
            "usage_advice": usage.status,
            "observed_minutes": usage.duration_minutes,
            "lid_warning": "check_lid" if usage.lid_warning else "none",
            "extension_until": usage.extension_until,
            "observed_at": now,
            "session_revision": session_state.revision,
            "session_status": "paused"
            if session_state.paused
            else "active"
            if active
            else "scheduled"
            if session
            else "idle",
            "cheap_rate": cheap,
            "standard_rate": standard,
            "power_down": grid.power_down,
            "outage": grid.outage,
            "rate_source": rate_source,
            "policy_target": decision.target,
            "policy_reason": decision.reason,
            "loss": model["loss"],
            "gain": model["gain"],
            "planning_gain": planning_gain(model),
            "recovery_gain": model.get("recovery_gain"),
            "recovery_heating_count": model.get("recovery_heating_count",0),
            "recovery_power_kw": model.get("recovery_power_kw"),
            "heating_power_kw": model.get("heating_power_kw"),
            "measured_power_kw": measured_kw,
            "water_change_status": "active" if maintenance_active else "inactive",
            "cooling_count": model["cooling_count"],
            "heating_count": model["heating_count"],
            "activity": "maintenance" if maintenance_active else inference.activity if inference is not None else activity.value,
            "usage_confidence": inference.confidence if inference is not None and not maintenance_active else None,
            "usage_support": ", ".join(key for key in ("people","lights","jets","patio_motion")
                if getattr(signals,key) is True) or None,
            "usage_profile": observed_profile(replace(signals,lid=inference.lid) if inference is not None else signals).value,
            "lid": inference.lid if inference is not None else signals.lid,
            "raw_lid": signals.lid,
            "water": reported_water,
            "requested": requested,
            "outside": ambient,
            "heating": heating,
            # The existing next_session field includes the active booking.
            "upcoming_start": next((item.start for item in upcoming if item.start > now), None),
            "next_session": session.start if session else None,
            "next_target": session.target if session else None,
            "mode": "observe_only",
        }
