"""HA ownership of explicitly opted-in single-command commissioning.

Observation setup is independent of physical control availability. Automatic
acceptance requires a separate opt-in and explicit administrator start.
"""
import asyncio
from time import monotonic
from datetime import datetime,timezone
from .probe_observation import ProbeObservation
from copy import deepcopy
from homeassistant.helpers.storage import Store
from .actuator_journal import Journal
from .commissioning_gate import CommissioningGate
from .controller_runtime import ControllerRuntime
from .automatic_driver import AutomaticDriver
from .ha_automatic_authority import AutomaticAuthority
from .ha_spa_frames import create_frame_provider
from .ha_spa_transport import create_transport
from .source_config import source_config,runtime_options
from .ha_supervised_evidence import administrator,evidence_report,supervised_evidence,age_grid_sample
from .spa_transport import reading
from .restart_review import review_record,matches_review

class ControllerOwner:
    def __init__(self,hass,entry,*,source_current):
        self.source_current=source_current
        self.hass=hass
        self.entry=entry
        self.journal=Journal(hass,entry.entry_id)
        self.restart_review=Store(hass,1,f"hottub_manager.{entry.entry_id}.restart_review")
        self.continuation = None
        self.schedule_store = Store(hass, 1, f"hottub_manager.{entry.entry_id}.schedule_enabled", private=True)
        self.persistent = None
        self.power_down_wait = None
        self.keep_running = False
        self.lock=asyncio.Lock()
        self.action_lock=asyncio.Lock()
        self.light_owner=None
        self.closed=False
        self.generation=0
        self.light_generation=0
        self.runtime=None
        self.automatic_authority=None
        self.automatic_driver=None
        self.automatic_task=None
        self.automatic_outcome=None
        self.diagnostic_frames=None
        self.control_frames=None
        self.powerwall_evidence=None
        self.measurement_observation=ProbeObservation()

    def test_enabled(self):
        return (not self.closed and self.source_current()
                and self.entry.options.get("supervised_test_enabled") is True
                and self.entry.options.get("lighting_test_enabled") is not True)

    def automatic_enabled(self):
        return (self.test_enabled()
                and self.entry.options.get("automatic_acceptance_enabled") is True)

    async def _grid_sample(self):
        if self.entry.options.get("outage_inverted") is not True:
            return None
        try:
            if self.powerwall_evidence is None:
                from .powerwall_evidence import create_powerwall_evidence
                self.powerwall_evidence=create_powerwall_evidence(self.hass)
            return await self.powerwall_evidence.read(
                self.entry.options.get("outage_entity"),self.hass.states)
        except Exception:
            return None

    def _automatic_running(self):
        return self.automatic_task is not None and not self.automatic_task.done()

    def _revoke_control(self):
        if self.power_down_wait is not None:
            self.power_down_wait.stop()
        self.measurement_observation.interrupt()
        if self.automatic_authority is not None:
            self.automatic_authority.revoke()
        if self.runtime is not None:
            self.runtime.revoke()
        if self.automatic_driver is not None:
            self.automatic_driver.stop()

    async def _drain_automatic(self):
        task=self.automatic_task
        if task is not None:
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                # A retired driver may already have been cancelled by HA.
                # Do not confuse that with cancellation of this drain caller.
                if not task.cancelled() or asyncio.current_task().cancelling():
                    raise
            except Exception:
                # The done callback records the terminal driver error. Its
                # failure cannot prevent closing the underlying runtime.
                pass

    async def status(self):
        async with self.lock:
            if self.closed:
                return {"state":"closed","physical_commands_enabled":False}
            try:
                pending=await self.journal.pending()
                acknowledged=await self.journal.acknowledged_record()
            except Exception:
                return {"state":"journal_unavailable","physical_commands_enabled":False}
            faulted=self.runtime is not None and self.runtime.supervised.actuator.faulted
            demand=self.runtime.demand_status() if self.runtime is not None else None
            running=self._automatic_running()
            armed=(running and not faulted and self.automatic_enabled() and self.runtime is not None
                   and self.runtime.automatic_epoch is not None
                   and self.automatic_authority is not None and self.automatic_authority.reviewed)
            releasing=(running and not faulted and self.automatic_enabled() and demand is not None
                       and demand["release_in_progress"] is True)
            last_cycle=getattr(getattr(self.automatic_driver,"last_result",None),"status",None)
            state=("recovery_required" if faulted or (pending and not running)
                   else "schedule_waiting" if self.persistent is not None and not running
                   else "waiting_for_power_down" if self.power_down_wait is not None and not running
                   else "automatic_releasing" if releasing else "automatic_grid_paused" if armed and last_cycle=="grid_paused"
                   else "automatic_source_paused" if armed and last_cycle=="source_paused"
                   else "automatic_manual_hold" if armed and demand is not None and demand.get("manual_hold") is True
                   else "automatic_armed" if armed
                   else "automatic_draining" if running else "disarmed")
            return {"state":state,
                    "physical_commands_enabled":bool((armed and last_cycle not in ("source_paused","grid_paused")
                        and not (demand is not None and demand.get("manual_hold") is True)) or releasing),
                    "last_acknowledged_command":acknowledged,
                    "automatic_demand":demand,
                    "automatic_controller":{"running":running,"armed":bool(armed),
                        "enabled":self.automatic_enabled(),
                        "strategy":self.entry.options.get("control_strategy","optimized"),
                        "persistent":self.persistent is not None,
                        "keep_running":True if self.persistent is not None else self.power_down_wait.keep_running if self.power_down_wait else self.keep_running and running,
                        "waiting_for_power_down":self.power_down_wait is not None,
                        "supervised_pass_available":self.runtime is not None and self.runtime.supervised_pass is not None,
                        "last_outcome":self.automatic_outcome,
                        "last_cycle":last_cycle},
                    "supervised_test_enabled":self.test_enabled()}

    async def diagnostics(self,actor,now):
        """Read packets via a separate provider; never create a transport/writer."""
        async with self.lock:
            if self.closed:
                return {"checks":{"controller":["Controller closed"]},"all_checks_clear":False,
                        "physical_commands_enabled":False}
            try:
                admin=await administrator(self.hass,actor)
                if not admin:
                    return {"checks":{"administrator":["Active administrator required"]},
                            "all_checks_clear":False,"physical_commands_enabled":False}
                entity=source_config(self.entry)["thermostat"]
                if self.diagnostic_frames is None:
                    self.diagnostic_frames=create_frame_provider(self.hass,entity,follow_replacements=True)
                grid_started=monotonic()
                grid_sample=await self._grid_sample()
                physical=None
                try:
                    frame=await asyncio.wait_for(self.diagnostic_frames(),5)
                    physical=reading(frame,monotonic())
                except Exception:
                    pass
                grid_sample=age_grid_sample(grid_sample,grid_started,monotonic())
                _,report=evidence_report(self.hass.states,self.entry.options,entity,physical,admin,now(),grid_sample=grid_sample)
                if self.closed:
                    report["checks"]["controller"]=["Controller closed"]
                    report["all_checks_clear"]=False
                    report["test_preview"]["evidence_clear"]=False
                    report["test_preview"]["enabled"]=False
                    report["local_test_preview"]["checks_clear_if_witnessed"]=False
                    report["local_test_preview"]["enabled"]=False
                    report["measurement_probe_preview"]["enabled"]=False
                    report["measurement_probe_preview"]["checks_clear_if_witnessed"]=False
                    report["local_test_preview"]["blockers"]["controller"]=["Controller closed"]
                return report
            except Exception:
                return {"checks":{"controller":["Diagnostic evidence unavailable"]},
                        "all_checks_clear":False,"physical_commands_enabled":False}

    async def initialize(self):
        """Construct one dormant runtime; never called by observer setup."""
        async with self.lock:
            if self.closed:
                raise RuntimeError("Controller owner closed")
            if not self.source_current():
                raise ValueError("Original spa thermostat unavailable or replaced")
            if self.runtime is not None:
                replaced=getattr(self.control_frames,"source_replaced",None)
                if not callable(replaced) or not replaced():
                    return self.runtime
                # A Spa Client reload invalidates the pinned transport, not
                # the journal or the previous acceptance record. Rebuild only
                # after the old driver stops and the journal is clear.
                if (self._automatic_running() or self.runtime.automatic_epoch is not None
                        or self.runtime.supervised.actuator.faulted or await self.journal.pending()):
                    raise ValueError("Spa Client replaced; unresolved control operation requires review")
                if self.automatic_authority is not None:
                    self.automatic_authority.revoke()
                await self.runtime.close()
                self.runtime=None
                self.automatic_authority=None
                self.control_frames=None
                if self.closed:
                    raise RuntimeError("Controller owner closed")
            pinned_options=runtime_options(self.entry.options)
            pinned_data=deepcopy(dict(self.entry.data))
            entity=source_config(self.entry)["thermostat"]
            def enabled():
                return (self.test_enabled() and self.entry.data==pinned_data
                        and runtime_options(self.entry.options)==pinned_options)
            def write_guard():
                return (enabled() and self.runtime is not None
                        and self.runtime.transmission_current())
            frames=create_frame_provider(self.hass,entity,follow_replacements=False)
            transport=create_transport(self.hass,entity,frames,monotonic,write_guard=write_guard)
            # Pin the provider before a permit can ever be prepared.
            initial=await transport.read()
            if not initial.available or not initial.fresh or not initial.celsius:
                raise ValueError("Physical source not verified")
            if self.closed:
                raise RuntimeError("Controller owner closed")
            await self.journal.pending()
            if (self.closed or self.entry.data!=pinned_data
                    or runtime_options(self.entry.options)!=pinned_options):
                raise RuntimeError("Controller configuration changed")
            self.journal.bind_source(transport.source_identity)
            async def evidence(actor):
                if not enabled():
                    return None
                from homeassistant.util import dt as dt_util
                result=await supervised_evidence(self.hass,self.entry,transport,actor,
                                                 dt_util.now,grid_reader=self._grid_sample)
                return result if enabled() else None
            async def local_evidence(actor):
                if not enabled():
                    return None
                from homeassistant.util import dt as dt_util
                result=await supervised_evidence(self.hass,self.entry,transport,actor,
                    dt_util.now,grid_reader=self._grid_sample,locally_witnessed=True)
                return result if enabled() else None
            strategy=pinned_options.get("control_strategy","optimized")
            observer=getattr(self.entry,"runtime_data",None)
            program_reader=getattr(observer,"current_target_program",None)
            program_current=getattr(observer,"target_program_is_current",None)
            program_status=getattr(observer,"target_program_snapshot",None)
            source_replaced=getattr(frames,"source_replaced",None)
            def automatic_config_current():
                # A pinned reader cannot recover after a Spa Client reload.
                # Retire its driver so persistent scheduling can revalidate
                # the installation. A missing packet alone is still a pause.
                return (enabled() and self.automatic_enabled() and observer is not None
                        and getattr(self.entry,"runtime_data",None) is observer
                        and getattr(observer,"closed",True) is False
                        and not (callable(source_replaced) and source_replaced()))
            def review_ready():
                data=getattr(observer,"data",None)
                if (not automatic_config_current() or getattr(observer,"last_update_success",False) is not True
                        or not isinstance(data,dict) or not callable(program_status)):
                    return False
                snapshot=program_status()
                if snapshot.status!="ready":
                    return False
                if strategy=="native":
                    program=snapshot.program
                    # The basic native strategy does not use the advanced
                    # forecast or thermal coefficients as write authority.
                    return (program is not None and program.strategy=="native"
                            and data.get("native_program_status")=="candidate")
                return strategy=="optimized" and data.get("commissioning_status")=="review_required"
            def now():
                from homeassistant.util import dt as dt_util
                return dt_util.now()
            authority=AutomaticAuthority(self.hass,self.entry,transport,entity,monotonic,now,self._grid_sample,
                configuration_current=automatic_config_current,review_ready=review_ready,
                proof_reader=lambda:self.runtime.acceptance_proof if self.runtime is not None else None,
                allow_planned_pause=strategy=="native")
            gate=CommissioningGate(Store(self.hass,1,
                f"hottub_manager.{self.entry.entry_id}.commissioning"),entity,monotonic,authority.evidence)
            self.runtime=ControllerRuntime(transport,self.journal,gate,evidence,monotonic,
                program_reader=program_reader,program_current=program_current,program_status=program_status,
                automatic_current=authority.current,release_evidence=authority.release_evidence,
                release_current=authority.release_current,strategy=strategy,
                planned_pause_current=authority.pause_current,local_evidence=local_evidence)
            self.automatic_authority=authority
            self.control_frames=frames
            return self.runtime

    async def start_automatic(self,actor,*,resume=False,locally_witnessed=False,
                              keep_running=False,continuation=None,wait_for_power_down=False,queued=None):
        """Explicit acceptance; resume requires the independently verified last acknowledgement.

        Never called during setup, reload or read-only diagnostics.
        """
        generation=self.generation
        async with self.action_lock:
            if not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            if self.closed or generation!=self.generation:
                return {"status":"automatic_disarmed"}
            if queued is not self.power_down_wait:
                return {"status": "waiting_for_power_down" if queued is None else "automatic_disarmed"}
            if queued is not None and (actor != queued.actor or not resume or locally_witnessed):
                return {"status": "automatic_disarmed"}
            if self.persistent is not None and continuation is not self.persistent:
                return {"status": "schedule_enabled"}
            if continuation is not None and ((continuation is not self.continuation and continuation is not self.persistent)
                    or continuation.actor != actor or not resume or locally_witnessed):
                return {"status":"automatic_disarmed"}
            if not self.automatic_enabled():
                return {"status":"automatic_disabled"}
            observer=getattr(self.entry,"runtime_data",None)
            if getattr(getattr(observer,"maintenance",None),"water_change_active",False) is True:
                return {"status":"water_change"}
            if self._automatic_running():
                return {"status":"driver_already_running"}
            if type(locally_witnessed) is not bool or (locally_witnessed and resume is not True):
                raise ValueError("Local witnessing is only for explicit reacceptance")
            if resume:
                if self.entry.options.get("control_strategy")!="native":
                    return {"status":"supervised_test_required"}
                try:
                    # Check the private receipt before constructing a transport.
                    saved=await self.restart_review.async_load()
                    if not isinstance(saved,dict) or not matches_review(saved,actor,saved.get("source"),
                            self.entry.data,self.entry.options):
                        return {"status":"restart_review_required"}
                    if self.closed or generation!=self.generation:
                        return {"status":"automatic_disarmed"}
                    runtime=await self.initialize()
                    if (self.closed or generation!=self.generation
                            or not matches_review(saved,actor,runtime.transport.source_identity,
                                                  self.entry.data,self.entry.options)):
                        return {"status":"restart_review_required"}
                    if queued is not None and await runtime.journal.acknowledged_record() != queued.record:
                        return {"status": "restart_review_required"}
                    if continuation is not None and not await continuation.matches(runtime.journal, saved):
                        return {"status":"restart_review_required"}
                    if continuation is not None or (queued is not None and queued.local):
                        from homeassistant.util import dt as dt_util

                        async def read_continuation(identity):
                            return await supervised_evidence(
                                self.hass, self.entry, runtime.transport, identity, dt_util.now,
                                grid_reader=self._grid_sample, continuing=True,
                            )

                        prepared = await runtime.prepare_reacceptance(
                            actor, continuation_reader=read_continuation
                        )
                    else:
                        prepared=await runtime.prepare_reacceptance(actor,locally_witnessed=locally_witnessed)
                    if not prepared:
                        if wait_for_power_down and runtime.resume_grid_only:
                            from .power_down_wait import queue_if_planned

                            waiting = await queue_if_planned(
                                self, actor, generation, locally_witnessed, keep_running
                            )
                            if waiting:
                                return waiting
                        return {"status":"standby_reacceptance_blocked","reason":runtime.reacceptance_blocker}
                except Exception:
                    return {"status":"standby_reacceptance_blocked","reason":"control_source_or_review_unavailable"}
            runtime=self.runtime
            authority=self.automatic_authority
            if runtime is None or authority is None:
                return {"status":"supervised_test_required"}
            if not resume and runtime.supervised_pass is None:
                return {"status":"supervised_test_required"}
            self.measurement_observation.interrupt()
            self.automatic_task=None
            self.automatic_driver=None
            started=False
            try:
                if not await authority.review(actor):
                    return {"status":"review_required"}
                persistent = self.persistent is not None and continuation is self.persistent
                if self.closed or generation!=self.generation or not await runtime.arm_automatic(
                    actor, persistent=persistent
                ):
                    return {"status":"automatic_disarmed"}
                if self.closed or generation!=self.generation:
                    return {"status":"automatic_disarmed"}
                restart_review_saved=None
                if not resume and runtime.strategy=="native":
                    try:
                        if not authority.current(actor,runtime.transport.source_identity):
                            raise ValueError("Acceptance evidence changed")
                        receipt=review_record(actor,runtime.transport.source_identity,
                                              self.entry.data,self.entry.options)
                        await self.restart_review.async_save(receipt)
                        restart_review_saved=True
                    except Exception:
                        # Optional future reacceptance evidence must never
                        # make a failed save into a reusable authorization.
                        restart_review_saved=False
                if self.closed or generation!=self.generation:
                    return {"status":"automatic_disarmed"}
                epoch=runtime.automatic_epoch
                if epoch is None:
                    return {"status":"automatic_disarmed"}
                if queued is not None:
                    queued.credit_manual_hold(runtime)
                driver=AutomaticDriver(runtime)
                work=driver.run(epoch)
                try:
                    task=self.hass.async_create_background_task(work,"hottub_manager automatic controller")
                except BaseException:
                    work.close()
                    raise
                self.automatic_driver=driver
                self.automatic_task=task
                self.automatic_outcome=None
                def retired(completed):
                    runtime.revoke_automatic_epoch(epoch)
                    if self.automatic_task is completed:
                        authority.revoke()
                        if completed.cancelled():
                            self.automatic_outcome="driver_cancelled"
                        elif completed.exception() is not None:
                            self.automatic_outcome="driver_error"
                        else:
                            self.automatic_outcome=completed.result().status
                task.add_done_callback(retired)
                self.keep_running = keep_running is True and resume and runtime.strategy == "native"
                started=True
                response={"status":"automatic_started"}
                if restart_review_saved is not None:
                    response["restart_review_saved"]=restart_review_saved
                return response
            finally:
                if not started:
                    authority.revoke()
                    # A failed review may be retried while the supervised proof
                    # remains valid. Never leave a successful but unowned arm.
                    if resume or runtime.automatic_epoch is not None:
                        runtime.revoke()

    async def supervised_action(self,actor,command,**data):
        """Serialize thermostat and light commissioning actions on this entry."""
        generation=self.generation
        if command=="cancel":
            if not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            # Invalidate queued requests and an initialization that has not
            # constructed its runtime yet, even if this caller stops waiting.
            self.generation+=1
            if self.persistent is not None:
                self.persistent.detach()
            self.keep_running = False
            self.continuation = None
            generation=self.generation
            self._revoke_control()
        async with self.action_lock:
            return await self._supervised_action(actor,command,generation,**data)

    async def _supervised_action(self,actor,command,generation,**data):
        """Only explicit authenticated actions can reach the single-test harness."""
        if not await administrator(self.hass,actor):
            raise PermissionError("Active administrator required")
        if self.closed:
            raise RuntimeError("Controller closed")
        if generation!=self.generation:
            raise RuntimeError("Controller request cancelled")
        if command in ("prepare","execute","prepare_local","execute_local","prepare_probe","execute_probe") and not self.test_enabled():
            raise ValueError("Supervised test is disabled in integration options")
        if command=="cancel":
            await self.schedule_store.async_remove()
            await self._drain_automatic()
            if self.runtime is not None:
                await self.runtime.cancel()
            return {"status":"cancelled"}
        if self.persistent is not None or self.power_down_wait is not None or self._automatic_running():
            raise RuntimeError("Stop automatic control before supervised testing")
        if self.automatic_authority is not None:
            self.automatic_authority.revoke()
        probe=command in ("prepare_probe","execute_probe")
        local=probe or command in ("prepare_local","execute_local")
        if local and self.entry.options.get("control_strategy")!="native":
            raise ValueError("Local commissioning requires native strategy")
        self.measurement_observation.interrupt()
        if command in ("execute","execute_local","execute_probe"):
            # A permit cannot survive an entry reload or restart.
            if self.runtime is None:
                return {"status":"invalid_permit","operation":None}
            if probe:
                permit=self.runtime.supervised.permit
                result=await self.runtime.execute(actor,data["token"],locally_witnessed=True,measurement_probe=True)
                if (result.status=="setpoint_unchanged" and permit is not None
                        and not self.closed and generation==self.generation):
                    self.measurement_observation.begin(monotonic(),datetime.now(timezone.utc),permit.target)
            else:
                result=await self.runtime.execute(actor,data["token"],locally_witnessed=True) if local else await self.runtime.execute(actor,data["token"])
        elif command in ("prepare","prepare_local","prepare_probe"):
            runtime=await self.initialize()
            if generation!=self.generation:
                raise RuntimeError("Controller request cancelled")
            if probe:
                permit=await runtime.prepare(actor,data["target"],locally_witnessed=True,measurement_probe=True)
            else:
                permit=await runtime.prepare(actor,data["target"],locally_witnessed=True) if local else await runtime.prepare(actor,data["target"])
            if generation!=self.generation:
                runtime.revoke()
                raise RuntimeError("Controller request cancelled")
            return {"status":"prepared","token":permit.token,"before":permit.before,
                    "target":permit.target,"expires_in_seconds":60}
        elif command in ("inspect_recovery","review_recovery"):
            runtime=await self.initialize()
            if generation!=self.generation:
                raise RuntimeError("Controller request cancelled")
            if command=="inspect_recovery":
                result=await runtime.inspect_recovery()
            else:
                async def authorize(identity):
                    return not self.closed and await administrator(self.hass,identity)
                result=await runtime.review_recovery(data["operation"],data["target"],actor,authorize)
        else:
            raise ValueError("Unknown supervised command")
        return {"status":result.status,"operation":result.operation}

    def lighting(self):
        if self.closed:
            raise RuntimeError("Controller closed")
        if self.light_owner is None:
            from .ha_light_commissioning import create_owner
            self.light_owner=create_owner(self.hass,self.entry,self._grid_sample,
                                          lambda:not self.closed and self.source_current())
        return self.light_owner

    async def lighting_status(self,now):
        from .ha_light_commissioning import preflight
        try:
            report=preflight(self.hass.states,self.entry.options,now())
            return {**report,**await self.lighting().status()}
        except Exception:
            return {"state":"unavailable","authorization":False,"enabled":False,
                    "blockers":["Lighting diagnostics unavailable"]}

    async def lighting_action(self,actor,command,**data):
        generation=self.light_generation
        if command=="cancel":
            if self.closed or not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            self.light_generation+=1
            generation=self.light_generation
            if self.light_owner is not None:
                self.light_owner.cancel_pending()
        async with self.action_lock:
            if self.closed or not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            if generation!=self.light_generation:
                raise RuntimeError("Lighting request cancelled")
            if (self.persistent is not None or self.power_down_wait is not None or self._automatic_running()) and command!="cancel":
                raise RuntimeError("Stop automatic control before lighting testing")
            owner=self.lighting()
            if command=="prepare":
                result=await owner.prepare(actor)
                if generation!=self.light_generation:
                    owner.cancel_pending()
                    raise RuntimeError("Lighting request cancelled")
                return result
            if command=="execute":
                return await owner.execute(actor,data["token"])
            if command=="cancel":
                return await owner.cancel()
            if command=="inspect_recovery":
                return await owner.recovery(actor)
            if command=="review_recovery":
                return await owner.recovery(actor,event=data["event"],observed=data["observed"],review=True)
            raise ValueError("Unknown lighting command")

    async def close(self):
        self.closed=True
        if self.persistent is not None:
            self.persistent.detach()
        self.generation+=1
        self.light_generation+=1
        self._revoke_control()
        if self.light_owner is not None:
            self.light_owner.revoke()
        async with self.action_lock:
            try:
                try:
                    await self._drain_automatic()
                finally:
                    if self.light_owner is not None:
                        await self.light_owner.close()
            finally:
                # A failed or cancelled optional light drain must not leave
                # the thermostat owner alive during entry retirement.
                async with self.lock:
                    if self.runtime is not None:
                        await self.runtime.close()
