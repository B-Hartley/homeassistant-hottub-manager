"""Read-only observer; deliberately contains no actuator."""
from datetime import timedelta, timezone
from dataclasses import replace
from contextlib import contextmanager
from .episode_collection import Collector, Sample
from .calibration_store import Calibration
from .thermal import ThermalModel
from .source_config import source_config, outside_temperature, runtime_options
from .heater_activity import heater_activity, has_action, native_action_version
from .model_validation import Reading
from .validation_store import ValidationStore
from math import isfinite
from time import monotonic
from .ha_spa_frames import create_frame_provider
from .physical_observation import observe,LastPacketWater
from .cooling_estimate import CoolingEstimate
from .water_sampling import WaterSampling
from .gesture_observation import GestureObservation
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
import logging
import asyncio
from .schedule_edit import edit,validate_live
from .advisory import forecast
from .fallback import fallback
from .thermostat_model import Hysteresis
from functools import partial
from .grid_inputs import read_grid
from .octopus_rates import read_octopus,repeating_rates
from .event_inputs import read_events,active_down,control_events,Feed
from .policy import Context, decide
from .shadow_control import shadow,ShadowStability
from .native_schedule import NativeSchedule,legacy_source,legacy_target,compare_legacy,timing_water
from .session_readiness import SessionReadiness
from .measurement_opportunity import preview as measurement_opportunities
from .evening_comparison import compare_evening
from hashlib import sha256
from .target_program import build_program,build_native_program,TargetProgram
from .observation_cycle import ObservationCycle
from .economic_blocks import EconomicBlocks
from .pulse_shadow import PulseShadow
from .shadow_audit_store import ShadowAuditStore
from .commissioning import readiness
from .version import VERSION
from .hysteresis_store import HysteresisStore
from .hysteresis_learning import Observation
from .switching_candidates import Packet as SwitchingPacket
from .session_store import SessionStore
from .maintenance import MaintenanceLog
from homeassistant.helpers.storage import Store
from .session_bridge import bookings, occurrences
from .session_state import temporary_flags
from .activity_inputs import read_signals
from .usage_tracker import UsageTracker
from .automatic_evidence import AutomaticEvidence,read_evidence
from .session_state import effective
from .usage_store import UsageStore
from .activity import classify, observed_profile, Activity
from .schedule_settings import default_settings, validate_settings, expand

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
        if self._passive_unsubscribe is not None:
            unsubscribe,self._passive_unsubscribe=self._passive_unsubscribe,None
            unsubscribe()

    async def async_shutdown(self):
        self.begin_shutdown()
        await super().async_shutdown()
        await self._operations_drained.wait()

    async def _async_setup(self):
        await self.calibration.load()
        await self.validator.load()
        await self.shadow_audit.load(dt_util.now().timestamp())
        if self.legacy_audit is not None:
            await self.legacy_audit.load(dt_util.now().timestamp())
        await self.hysteresis.load()
        await self.session_store.load()
        await self.usage_store.load()
        # Read the already-received packet more often, without polling the spa
        # network or recalculating the tariff plan. The normal refresh remains 30s.
        from homeassistant.helpers.event import async_track_time_interval
        if not self.closed and self._passive_unsubscribe is None:
            self._passive_unsubscribe=async_track_time_interval(
                self.hass,self._sample_passively,timedelta(seconds=5))

    def _water_evidence(self,frame,physical,packet_now,signals,ambient,model):
        physical.update(self.water_sampling.update(frame,physical,packet_now))
        return self.cooling_estimate.update(packet_now,frame,physical,signals,ambient,model)

    async def _sample_passively(self,_now):
        """Read-only cache sampling; no actuator, planner or persistent writes."""
        if self.closed or self._passive_busy:
            return
        self._passive_busy=True
        probe=getattr(getattr(self,"controller_owner",None),"measurement_observation",None)
        try:
            with self.operation():
                if not self._program_configuration_current():
                    if probe is not None:
                        probe.interrupt()
                    self.water_sampling.reset()
                    self.cooling_estimate.reset("configuration_changed")
                    return
                frame=await self._passive_frames()
                if self.closed or not self._program_configuration_current():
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
            from .telegram_status import status
            from .telegram_dispatch import Outcome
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
        with self.operation():
            async with self.mutation_lock:
                self.ensure_active()
                if runtime_options(self.entry.options)!=self.loaded_runtime_options:
                    raise ValueError("Maintenance configuration changed; reload the integration")
                return await self.maintenance.command(self.hass.states,self.entry.options,
                    dt_util.now().timestamp(),self.session_store.state.chlorine_added_at,**data)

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
            grid=read_grid(self.hass.states,options)
            feed=read_events(self.hass.states,options,now)
            native_clear=bool(options.get("octopus_power_down_events")) and feed.status=="fresh"
            # Native joined-event evidence is a valid Power Down source, but
            # an absent or stale feed is never an implicit clearance.
            physical_clear=(physical.get("spa_status")=="fresh_high_range"
                            and physical.get("spa_target_agreement")=="match"
                            and physical.get("spa_native_mode")=="ready")
            blocked=(not physical_clear or state.paused or grid.outage!="clear"
                     or not (grid.power_down=="clear" or (grid.power_down=="not_configured" and native_clear))
                     or feed.status not in ("fresh","not_configured")
                     or active_down(Feed(control_events(feed.events),feed.status),now))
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

    def _program_configuration_current(self):
        return (source_config(self.entry)["thermostat"]==self._program_source
                and runtime_options(self.entry.options)==self.loaded_runtime_options
                and self.entry.options.get("schedule",self.settings)==self.settings)

    def _target_program_inputs_current(self,p):
        """Check a completed calculation before publishing its cycle."""
        if (self.closed or self.session_store.save_uncertain or not isinstance(p,TargetProgram)
                or p!=self.target_program or not p.usable(monotonic())
                or p.source!=self._program_source
                or self.entry.options.get("schedule_revision",0)!=p.schedule_revision
                or self.session_store.state.revision!=p.session_revision
                or not self._program_configuration_current()):
            return False
        return True

    def target_program_snapshot(self):
        """Describe completed work or a bounded refresh without reusing old work."""
        snapshot=self._observation_cycle.snapshot(self._program_source,monotonic())
        if self.closed:
            return replace(snapshot,status="closed")
        if self.session_store.save_uncertain:
            return replace(snapshot,status="storage_uncertain")
        if not self._program_configuration_current():
            return replace(snapshot,status="configuration_changed")
        source=self.hass.states.get(self._program_source)
        if source is None or source.state in ("unknown","unavailable"):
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

    async def _observe(self):
        if self.telegram_planner is not None:
            self.telegram_planner.reconcile()
        program_observed=monotonic()
        config=source_config(self.entry)
        source=self.hass.states.get(config["thermostat"])
        available=source is not None and source.state not in ("unknown","unavailable")
        water=numeric(source.attributes.get("current_temperature")) if available else None
        requested=numeric(source.attributes.get("temperature")) if available else None
        frame=await self.spa_frames()
        packet_now=monotonic()
        physical=observe(frame,packet_now,requested)
        if (physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_target_agreement")!="match"
                or physical.get("spa_native_mode")!="ready"):
            self._observation_cycle.fail(self._observation_cycle.generation,"source_unavailable")
        physical.update(self.last_packet_water.update(frame,packet_now,physical))
        if physical["spa_thermal_source"]=="packet":
            water=physical["spa_physical_water"]
        physical["spa_connection"]=self.spa_frames.connection_diagnostics()
        native_blocked=physical["spa_native_mode"] not in ("ready","legacy_unknown","unavailable")
        ambient=outside_temperature(self.hass.states,config.get("outside"))
        # Update both sampling trackers before the first subsequent await; a
        # timer tick must never make this refresh process an older frame twice.
        signals=read_signals(self.hass.states,self.entry.options.get("activity_bindings",{}))
        prior_model=self.calibration.model()
        self._passive_model=prior_model
        self._passive_model_episodes=self.calibration.episodes
        cooling=self._water_evidence(frame,physical,packet_now,signals,ambient,prior_model)
        physical['spa_passive_polls']=self._passive_polls
        now=dt_util.now()
        gesture_status=self.gesture_observation.update(now.timestamp(),physical,finish_threshold=config['finish_threshold'])
        await self._automatic_adjust(now,physical)
        session_state=self.session_store.state
        program_schedule_revision=self.entry.options.get("schedule_revision",0)
        self._refresh_revisions=(program_schedule_revision,session_state.revision)
        upcoming=list(occurrences(session_state,self.recurring(now),now))
        if session_state.paused:
            upcoming=[]
        session=upcoming[0] if upcoming else None
        ready_by=None
        heat_at=None
        reason="No upcoming session"
        if session:
            reason=("Spa packet reports no water temperature" if physical["spa_thermal_status"]=="packet_water_unknown"
                    else "Waiting for usable water temperature")
            if water is not None:
                duration=timedelta(hours=max(0,session.target-water)/config["net_rate"])
                heat_at=session.start-duration
                ready_by=max(now,heat_at)+duration
                reason="Fallback estimate only: no learned heat-loss model"
        activity=classify(signals,self.previously_occupied)
        profile="closed" if signals.lid=="closed" and signals.jets is False else observed_profile(signals).value
        # Do not reinterpret Ready as heating if an action or version temporarily disappears.
        self.native_heater_action_seen = (self.native_heater_action_seen
            or has_action(source)
            or native_action_version(physical["spa_connection"].get("client_version")))
        heating=heater_activity(source, allow_legacy=config.get("learn_from_mode",False)
            and not self.native_heater_action_seen) if available else None
        if physical["spa_thermal_source"]=="packet":
            heating=physical["spa_physical_heating"]
        # Collect only when the user explicitly opts in and has mapped the cover and jets.
        # Prefer packet evidence; legacy mode inference requires explicitly verified semantics.
        sample=None
        if (not native_blocked and config.get("learn_from_mode",False) and water is not None and ambient is not None and heating is not None
                and physical["spa_status"]=="fresh_high_range" and physical["spa_target_agreement"]=="match"):
            sample=Sample(now.timestamp(),water,ambient,heating,profile)
        held_water=(cooling["spa_water_report_may_be_held"] or physical["spa_sampling_uncertain"])
        cooling["spa_water_report_may_be_held"]=held_water
        physical["spa_water_report_may_be_held"]=held_water
        session_readiness=self.session_readiness.update(now,session,physical)
        # A possibly held idle report remains visible, but is not a learning
        # observation or a water-dependent control input.
        reported_water=water
        if held_water:
            sample=None
            water=None
            heat_at=ready_by=None
            if session is not None:
                reason="Water report may be held or unsettled; awaiting circulation evidence"
        validation_reading=None
        # Condition-only packets can bridge a cooling validation window, not
        # a learning episode or control decision. Endpoints still require
        # independently qualified flow-associated numeric water.
        endpoint_cooling=(config.get("learn_from_mode") is True and frame is not None
            and physical["spa_status"]=="fresh_high_range"
            and physical["spa_thermal_source"]=="packet"
            and physical["spa_target_agreement"]=="match"
            and physical["spa_native_mode"]=="ready"
            and type(frame.circulation) is bool and heating is False
            and signals.lid=="closed" and signals.jets is False and signals.people is False
            and physical["spa_physical_pump1"]=="Off" and physical["spa_physical_pump2"]=="Off"
            and ambient is not None)
        if endpoint_cooling:
            measured=(sample.water if sample is not None and physical["spa_water_sampling"]
                      in ("flow_sample","post_flow_report") else None)
            validation_reading=Reading(frame.received,measured,ambient,False,
                                       frame.target,frame.sequence)
        elif (sample is not None and profile=="closed" and signals.jets is False
                and physical["spa_status"]=="fresh_high_range" and physical["spa_target_agreement"]=="match"):
            stamp=frame.received if physical["spa_thermal_source"]=="packet" else sample.timestamp
            validation_reading=Reading(stamp,sample.water,sample.ambient,sample.heating)
        episode=self.collector.push(sample)
        if self.collector.quarantine_until is not None and now.timestamp()<self.collector.quarantine_until:
            validation_reading=None
        await self.validator.observe(validation_reading,prior_model["loss"],prior_model["gain"],
            source=physical["spa_thermal_source"],allow_unmeasured_cooling=endpoint_cooling)
        if episode is not None:
            await self.calibration.add(episode)
        model=self.calibration.model()
        if session and water is not None and ambient is not None and model["loss"] is not None and model["gain"] is not None:
            # Power is irrelevant to temperature-only prediction; no cost estimate here.
            thermal=ThermalModel(model["loss"],model["gain"],1)
            horizon=max(0,(session.start-now).total_seconds()/3600)
            try:
                duration,_=thermal.late_heat(water,ambient,horizon,session.target)
                heat_at=max(now,session.start-timedelta(hours=duration))
                ready_by=max(now,session.start)
                reason="Provisional learned closed-cover forecast; constant outside temperature"
            except ValueError:
                heat_at=now
                ready_by=None
                reason="Learned model predicts deadline may be unreachable"

        options=self.entry.options
        advice={"status":"awaiting_calibration_or_tariffs","target":None,"cost":None,"heat_start":None}
        grid=read_grid(self.hass.states,options)
        feed=read_events(self.hass.states,options,now)
        actual_down=active_down(feed,now)
        planning_events=control_events(feed.events)
        event_down=active_down(Feed(planning_events,feed.status),now)
        feed_unknown=feed.status not in ('fresh','not_configured')
        grid_blocked=grid.blocked or event_down or feed_unknown
        planning_blocked=grid_blocked or native_blocked
        # Learn only during opted-in, closed-cover, verified readback and clear grid.
        native_clear=bool(options.get("octopus_power_down_events")) and feed.status=="fresh"
        observation=None
        if (not native_blocked and config.get("learn_from_mode") and profile=="closed" and signals.jets is False
                and physical["spa_status"]=="fresh_high_range" and physical["spa_target_agreement"]=="match"
                and not grid_blocked and grid.outage=="clear" and (grid.power_down=="clear" or native_clear)
                and water is not None and heating is not None):
            observation=Observation(now.timestamp(),water,physical["spa_physical_target"],heating)
        await self.hysteresis.observe(observation,source=physical["spa_thermal_source"])
        # Track physical heater/setpoint continuity through idle water gaps
        # separately from the existing stricter thermostat-learning cohort.
        candidate_packet=None
        if (config.get("learn_from_mode") is True and frame is not None
                and physical["spa_status"]=="fresh_high_range"
                and physical["spa_target_agreement"]=="match"
                and physical["spa_thermal_source"]=="packet"
                and physical["spa_native_mode"]=="ready"
                and type(frame.circulation) is bool and type(heating) is bool
                and signals.lid=="closed" and signals.jets is False and signals.people is False
                and physical["spa_physical_pump1"]=="Off" and physical["spa_physical_pump2"]=="Off"
                and not grid_blocked and grid.outage=="clear"
                and (grid.power_down=="clear" or native_clear)):
            measured=water if physical["spa_water_sampling"] in ("flow_sample","post_flow_report") else None
            candidate_packet=SwitchingPacket(frame.received,frame.sequence,frame.target,heating,measured)
        await self.hysteresis.observe_candidate(candidate_packet)
        blockers=[]
        if grid.outage in ("active","unknown"): blockers.append("outage_"+grid.outage)
        if grid.power_down in ("active","unknown"): blockers.append("power_down_"+grid.power_down)
        if event_down: blockers.append("joined_power_down_active" if actual_down else "power_down_advance_margin")
        if feed_unknown: blockers.append("event_feed_"+feed.status)
        if native_blocked: blockers.append("native_mode_"+physical["spa_native_mode"])
        blocking_reason=", ".join(blockers) or "clear"
        cheap,standard=grid.cheap,grid.standard
        if options.get("octopus_repeating"):
            native_rates,rate_source,cheap,standard=repeating_rates(self.hass.states,options,now,self.hass.config.time_zone)
        else:
            native_rates,rate_source=read_octopus(self.hass.states,options,now)
        if rate_source=="native_unavailable":
            advice["status"]="native_rates_unavailable"
        power=numeric(options.get("heater_power"))
        if grid_blocked:
            advice["status"]="grid_blocked_or_unknown"
        if native_blocked:
            advice["status"]="native_mode_inhibited"
        if not planning_blocked and session is None:
            # No booking needs no temperature, model or tariff calculation.
            advice=fallback(now,None,None,config["net_rate"],self.hass.config.time_zone,planning_events)
        if (not planning_blocked and session is not None and water is not None and ambient is not None and model["loss"] is not None
                and model["gain"] is not None and rate_source!="native_unavailable"
                and (native_rates or (cheap is not None and standard is not None))
                and power is not None and power>0 and 28<=water<=40):
            thermal=ThermalModel(model["loss"],model["gain"],power)
            try:
                switching=self.hysteresis.summary()
                band=None
                if switching["hysteresis_status"]=="provisional" and type(heating) is bool:
                    try:
                        band=Hysteresis(switching["hysteresis_start_offset"],switching["hysteresis_stop_offset"])
                    except ValueError:
                        pass
                # Reuse only a continuous, still eligible observer commitment.
                committed=self.economic_blocks.block if (
                    self.economic_blocks.last is not None
                    and 0<now.timestamp()-self.economic_blocks.last<=90
                    and signals.people is False and signals.jets is False and signals.lid=="closed"
                    and not session_state.paused
                    and physical["spa_status"]=="fresh_high_range"
                    and physical["spa_target_agreement"]=="match"
                    and grid.outage=="clear" and (grid.power_down=="clear" or native_clear)
                ) else None
                advice=await self.hass.async_add_executor_job(partial(
                    forecast,thermal,water,ambient,now,upcoming,self.hass.config.time_zone,cheap if cheap is not None else 0,
                    standard if standard is not None else 0,planning_events,None,28,native_rates,heating=heating,band=band,committed=committed))
            except ValueError:
                advice={"status":"invalid_planning_inputs","target":None,"cost":None,"heat_start":None}
        if not planning_blocked and advice["status"] in ("awaiting_calibration_or_tariffs","native_rates_incomplete","invalid_planning_inputs"):
            advice=fallback(now,session,water,config["net_rate"],self.hass.config.time_zone,planning_events)
            if session is not None and advice["status"]=="fallback_unavailable" and physical["spa_thermal_status"]=="packet_water_unknown":
                advice={**advice,"status":"packet_water_unknown","method":None}
            elif session is not None and advice["status"]=="fallback_unavailable" and held_water:
                advice={**advice,"status":"water_measurement_uncertain","method":None}
        active=next((s for s in upcoming if s.start<=now<s.end),None)
        active_booking=bookings([active])[0] if active else None
        pulse,boost=temporary_flags(session_state,active_booking,now.timestamp(),occupied=activity==Activity.OCCUPIED,blocked=planning_blocked)
        decision=decide(Context(maintenance=native_blocked,available=available and not feed_unknown and "unknown" not in (grid.power_down,grid.outage),power_down=grid.power_down=="active" or event_down,outage=grid.outage=="active",paused=session_state.paused,active_target=active.target if active else None,pulse=pulse,boost=boost,occupied=activity==Activity.OCCUPIED))
        if session_state.paused:
            advice={"status":"paused","target":None,"cost":None,"heat_start":None}
        economic_target=self.economic_blocks.update(now,advice,water,session.id if session else None,
            session.target if session else None,session_start=session.start if session else None,
            events=planning_events,eligible=not planning_blocked and not session_state.paused
            and not active and signals.people is False and signals.jets is False and signals.lid=="closed"
            and physical.get("spa_status")=="fresh_high_range" and physical.get("spa_target_agreement")=="match"
            and grid.outage=="clear" and (grid.power_down=="clear" or native_clear))
        if advice.get("status")=="fallback":
            economic_target=advice["target"] if (not planning_blocked and not session_state.paused
                and not active and signals.people is False and signals.jets is False and signals.lid=="closed"
                and physical.get("spa_status")=="fresh_high_range" and physical.get("spa_target_agreement")=="match"
                and grid.outage=="clear" and (grid.power_down=="clear" or native_clear)) else None
        scheduled_pulse=self.pulse_shadow.update(now,session,active=active is not None,paused=session_state.paused,
            eligible=not planning_blocked and grid.outage=="clear" and (grid.power_down=="clear" or native_clear)
            and signals.people is False and signals.jets is False and signals.lid=="closed"
            and physical.get("spa_status")=="fresh_high_range" and physical.get("spa_target_agreement")=="match")
        hypothetical=shadow(now,physical=physical,grid=grid,feed=feed,event_down=event_down,
            paused=session_state.paused,active_target=active.target if active else None,
            advice=advice,water=water,session_target=session.target if session else None,
            occupied=activity==Activity.OCCUPIED,pulse=pulse,boost=boost,
            native_down_configured=bool(options.get("octopus_power_down_events")),economic_target=economic_target,use_blocks=True,scheduled_pulse=scheduled_pulse)
        # Independent time-based schedule, evaluated even while the advanced
        # optimizer is blocked. Neither this preview nor the benchmark writes.
        native,native_timing=self.native_schedule.update(now,session=session,physical=physical,cooling=cooling,grid=grid,feed=feed,
            quiet=signals.people is False and signals.jets is False and signals.lid=="closed"
            and physical.get("spa_physical_pump1")=="Off" and physical.get("spa_physical_pump2")=="Off",
            event_down=event_down,paused=session_state.paused,net_rate=config["net_rate"],
            zone=self.hass.config.time_zone,events=planning_events,
            cheap_rate=cheap,rates=native_rates,
            native_down_configured=bool(options.get("octopus_power_down_events")))
        # Read-only measurement opportunities; never delay or change the native program.
        measurement_evidence=read_evidence(self.hass.states,options.get("activity_bindings",{}),now,
            physical_pumps=(physical.get("spa_physical_pump1"),physical.get("spa_physical_pump2")),
            atomic_bindings=options.get("activity_evidence_bindings",{}))
        measurement_preview=measurement_opportunities(now,session,physical,native_timing,
            paused=session_state.paused,grid_clear=not grid_blocked and grid.outage=="clear"
            and (grid.power_down=="clear" or (grid.power_down=="not_configured" and native_clear)),
            quiet=measurement_evidence.finished and measurement_evidence.people_sample is not None
            and measurement_evidence.lid_sample is not None,
            prior_at=self.session_readiness.before[0] if self.session_readiness.before is not None else None)
        # Comparison only: never feed these candidates into the native program.
        evening_water,evening_basis=timing_water(physical,cooling)
        evening=compare_evening(now,session,zone=self.hass.config.time_zone,
            water=evening_water,water_basis=evening_basis,ambient=ambient,
            model=model,power=power,cheap=cheap,standard=standard,rates=native_rates,
            events=planning_events,eligible=not planning_blocked and not session_state.paused
            and signals.people is False and signals.jets is False and signals.lid=="closed"
            and physical.get("spa_physical_target")==28 and physical.get("spa_physical_heating") is False
            and physical.get("spa_physical_pump1")=="Off" and physical.get("spa_physical_pump2")=="Off"
            and grid.outage=="clear" and feed.status in ("fresh","not_configured"))
        legacy,legacy_status=legacy_target(self.hass.states,options.get("legacy_target_entity"))
        compared,benchmark=compare_legacy(native,legacy,legacy_status)
        if self.legacy_audit is not None:
            await self.legacy_audit.observe(now.timestamp(),compared,
                {"spa_physical_target":benchmark["legacy_rounded_target"]})
            comparison_audit=self.legacy_audit.summary(now.timestamp())
            benchmark.update(native_legacy_compared_minutes=round(comparison_audit["shadow_match_minutes"]+comparison_audit["shadow_change_minutes"],1),
                native_legacy_mean_difference=comparison_audit["shadow_mean_difference"],
                native_legacy_max_difference=comparison_audit["shadow_max_difference"])
        # Fixed-boundary intent already stabilizes economic decisions; do not delay safety or session decisions.
        await self.shadow_audit.observe(now.timestamp(),hypothetical,physical)
        audit=self.shadow_audit.summary(now.timestamp())
        commissioning=readiness(self.validator.summary(),audit,physical,grid,feed,event_down,
            bool(options.get('octopus_power_down_events')),advice['status'],self.hysteresis.summary(),
            maintenance_forecast=advice.get('maintenance_forecast'))
        # Use conservative display estimates for missing or possibly held
        # idle reports; never substitute them into shadow, learning or programs.
        display_advice=advice
        forecast_basis="reported_water" if water is not None and not held_water else "unavailable"
        estimated_low=cooling.get("estimated_water_low")
        if held_water:
            heat_at=ready_by=None
            # Temperature uncertainty must not erase an independent grid,
            # pause, native-mode, no-booking or tariff-source status.
            if session is not None and not planning_blocked and not session_state.paused and advice.get("status") in ("fallback_unavailable","water_measurement_uncertain","awaiting_calibration_or_tariffs","invalid_planning_inputs"):
                display_advice={"status":"water_measurement_uncertain","target":None,"cost":None,"heat_start":None}
        if ((water is None or held_water) and session is not None and not planning_blocked
                and not session_state.paused and estimated_low is not None):
            display_advice=fallback(now,session,estimated_low,config["net_rate"],
                                    self.hass.config.time_zone,planning_events)
            usable_estimate=28<=estimated_low<=40
            forecast_basis="estimated_cooling_lower" if usable_estimate else "unavailable"
            reason=("Water report is not independently qualified by settled circulation; "
                    "lower provisional cooling estimate used for display only" if held_water else
                    "Provisional cooling estimate: planning from the lower allowance; not measured or authorized")
            if not usable_estimate:
                reason="Cooling estimate outside planning range; water-dependent forecast withheld"
            if (usable_estimate and ambient is not None and model["loss"] is not None and model["gain"] is not None
                    and rate_source!="native_unavailable" and power is not None and power>0
                    and (native_rates or (cheap is not None and standard is not None))):
                try:
                    candidate=await self.hass.async_add_executor_job(partial(
                        forecast,ThermalModel(model["loss"],model["gain"],power),
                        estimated_low,ambient,now,upcoming,self.hass.config.time_zone,
                        cheap if cheap is not None else 0,standard if standard is not None else 0,
                        planning_events,None,28,native_rates,heating=False))
                    if candidate.get("status") in ("advisory","active_session","infeasible","no_booking"):
                        display_advice=candidate
                except ValueError:
                    pass
            heat_at=display_advice.get("heat_start")
            # No measured readiness claim can be made from the estimate.
            ready_by=None
        # The optimizer only covers 24 hours. A later booking is still real;
        # its empty cost plan must not claim there is no booking or a zero cost.
        # Keep this presentation correction separate from control evidence.
        if (display_advice.get("status")=="no_booking" and session is not None
                and session.start>=now+timedelta(hours=24)):
            display_advice={**display_advice,"status":"outside_forecast_horizon","cost":None}
            reason="Next session is outside the 24-hour tariff forecast window"
            if forecast_basis=="estimated_cooling_lower":
                reason+="; water temperature is estimated, not measured"
        # Include recently ended bookings for advisory extensions only.
        all_bookings={b.id:b for b in bookings(self.recurring(now))}
        all_bookings.update({b.id:b for b in session_state.bookings})
        recent=max((b for b in all_bookings.values() if b.start<=now.timestamp()<b.end+1800 and b.id not in session_state.cancelled),key=lambda b:b.end,default=None)
        next_start=min((b.start for b in all_bookings.values() if b.start>now.timestamp() and b.id not in session_state.cancelled),default=None)
        usage=self.usage_tracker.update(now.timestamp(),signals,active_booking or recent,blocked=grid_blocked,paused=session_state.paused,next_start=next_start)
        if usage.completed is not None:
            await self.usage_store.add(usage.completed)
        usage_summary=self.usage_store.summary(now.timestamp(),self.hass.config.time_zone)
        if activity == Activity.OCCUPIED:
            self.previously_occupied=True
        elif activity == Activity.POSSIBLY_FINISHED:
            self.previously_occupied=False
        selected=active or session
        program_args=dict(source=config["thermostat"],observed=program_observed,now=monotonic(),
            schedule_revision=program_schedule_revision,session_revision=session_state.revision,
            booking=selected.id if selected else None)
        native_program,native_status=build_native_program(native,physical,**program_args,
            booking_target=selected.target if selected else None)
        strategy=options.get("control_strategy","optimized")
        if strategy=="native":
            program,program_status=native_program,native_status
        elif strategy=="optimized":
            program,program_status=build_program(hypothetical,physical,**program_args,
                active_target=active.target if active else None,advice=advice)
        else:
            program,program_status=None,"invalid_strategy"
        self.target_program=program
        if program is not None and not self._target_program_inputs_current(program):
            self.target_program=None
            program_status="configuration_changed"
        probe=getattr(getattr(self,"controller_owner",None),"measurement_observation",None)
        measurement=probe.summary(monotonic()) if probe is not None else {"measurement_observation_status":"not_tested"}
        return {**physical,**cooling,**benchmark,**native_timing,**evening,**session_readiness,**measurement,**measurement_preview,"control_strategy":strategy,"native_program_status":native_status,"native_schedule_target":native.target,"native_schedule_reason":native.reason,"native_schedule_comparison":native.comparison,"forecast_basis":forecast_basis,"target_program_status":program_status,"scheduled_pulse_shadow":"active" if scheduled_pulse else "inactive","gesture_observation":gesture_status,**self.hysteresis.summary(),**self.validator.summary(),**audit,**commissioning,"integration_version":VERSION,"expected_card_version":VERSION,"shadow_target":hypothetical.target,"shadow_reason":hypothetical.reason,"shadow_comparison":hypothetical.comparison,"forecast_blocking_reason":blocking_reason,"stored_calibration_count":len(self.calibration.episodes),"calibration_profile":profile,"event_feed_status":feed.status,"confirmed_event_count":len(feed.events),"usage_count":usage_summary["count"],"usage_total_minutes":usage_summary["minutes"],"usage_advice":usage.status,"observed_minutes":usage.duration_minutes,"lid_warning":"check_lid" if usage.lid_warning else "none","extension_until":usage.extension_until,"observed_at":now,"session_revision":session_state.revision,"session_status":"paused" if session_state.paused else "active" if active else "scheduled" if session else "idle","cheap_rate":cheap,"standard_rate":standard,"power_down":grid.power_down,"outage":grid.outage,"rate_source":rate_source,"tariff_status":display_advice["status"],"forecast_method":display_advice.get("method"),"forecast_maintenance":display_advice.get("maintenance_forecast"),"forecast_timeline":display_advice.get("timeline",[]),"forecast_cost":display_advice["cost"],"forecast_heat_start":display_advice["heat_start"],"policy_target":decision.target,"policy_reason":decision.reason,"loss":model["loss"],"gain":model["gain"],"cooling_count":model["cooling_count"],"heating_count":model["heating_count"],"activity":activity.value,"usage_profile":observed_profile(signals).value,
                "lid":signals.lid,"water":reported_water,"requested":requested,"outside":ambient,
                "heating":heating,
                "next_session":session.start if session else None,
                "next_target":session.target if session else None,
                "estimated_heat_start":heat_at,"estimated_ready":ready_by,
                "reason":reason,"mode":"observe_only"}
