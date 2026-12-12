"""HA ownership of explicitly opted-in single-command commissioning.

Observation setup is independent of physical control availability. Completed
observations can notify an already armed runtime; the installed gate denies arming.
"""
import asyncio
from time import monotonic
from homeassistant.helpers.storage import Store
from .actuator_journal import Journal
from .automatic_dispatch import AutomaticDispatch
from .commissioning_gate import CommissioningGate
from .controller_runtime import ControllerRuntime
from .ha_spa_frames import create_frame_provider
from .ha_spa_transport import create_transport
from .source_config import source_config,runtime_options
from .ha_supervised_evidence import administrator,evidence_report,supervised_evidence,age_grid_sample
from .spa_transport import reading

async def deny(_actor):
    return None

class ControllerOwner:
    def __init__(self,hass,entry):
        self.hass=hass
        self.entry=entry
        self.journal=Journal(hass,entry.entry_id)
        self.lock=asyncio.Lock()
        self.action_lock=asyncio.Lock()
        self.light_owner=None
        self.closed=False
        self.runtime=None
        self.automatic_dispatch=AutomaticDispatch()
        self.diagnostic_frames=None
        self.powerwall_evidence=None

    def observation_completed(self,generation):
        """Never initialize a writer or arm the gate from an observation."""
        if not self.closed:
            self.automatic_dispatch.notify(self.runtime,generation)

    def test_enabled(self):
        return (not self.closed and self.entry.options.get("supervised_test_enabled") is True
                and self.entry.options.get("lighting_test_enabled") is not True)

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
            return {"state":"recovery_required" if pending or faulted else "disarmed",
                    "physical_commands_enabled":False,
                    "last_acknowledged_command":acknowledged,
                    "automatic_demand":demand,
                    "automatic_dispatch":self.automatic_dispatch.status(),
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
                return report
            except Exception:
                return {"checks":{"controller":["Diagnostic evidence unavailable"]},
                        "all_checks_clear":False,"physical_commands_enabled":False}

    async def initialize(self):
        """Construct one dormant runtime; never called by observer setup."""
        async with self.lock:
            if self.closed:
                raise RuntimeError("Controller owner closed")
            if self.runtime is not None:
                return self.runtime
            pinned_options=runtime_options(self.entry.options)
            entity=source_config(self.entry)["thermostat"]
            def enabled():
                return self.test_enabled() and runtime_options(self.entry.options)==pinned_options
            def write_guard():
                return (enabled() and self.runtime is not None
                        and self.runtime.transmission_current())
            frames=create_frame_provider(self.hass,entity,follow_replacements=False)
            transport=create_transport(self.hass,entity,frames,monotonic,write_guard=write_guard)
            # Pin the provider before a permit can ever be prepared.
            initial=await transport.read()
            if not initial.available or not initial.fresh or not initial.celsius:
                raise ValueError("Physical source not verified")
            gate=CommissioningGate(Store(self.hass,1,
                f"hottub_manager.{self.entry.entry_id}.commissioning"),entity,monotonic,deny)
            if self.closed:
                raise RuntimeError("Controller owner closed")
            await self.journal.pending()
            if self.closed or runtime_options(self.entry.options)!=pinned_options:
                raise RuntimeError("Controller configuration changed")
            self.journal.bind_source(transport.source_identity)
            async def evidence(actor):
                if not enabled():
                    return None
                from homeassistant.util import dt as dt_util
                result=await supervised_evidence(self.hass,self.entry,transport,actor,
                                                 dt_util.now,grid_reader=self._grid_sample)
                return result if enabled() else None
            observer=getattr(self.entry,"runtime_data",None)
            program_reader=getattr(observer,"current_target_program",None)
            program_current=getattr(observer,"target_program_is_current",None)
            program_status=getattr(observer,"target_program_snapshot",None)
            self.runtime=ControllerRuntime(transport,self.journal,gate,evidence,monotonic,
                program_reader=program_reader,program_current=program_current,program_status=program_status)
            return self.runtime

    async def supervised_action(self,actor,command,**data):
        """Serialize thermostat and light commissioning actions on this entry."""
        if command=="cancel":
            if not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            if self.runtime is not None:
                self.runtime.revoke()
        async with self.action_lock:
            return await self._supervised_action(actor,command,**data)

    async def _supervised_action(self,actor,command,**data):
        """Only explicit authenticated actions can reach the single-test harness."""
        if not await administrator(self.hass,actor):
            raise PermissionError("Active administrator required")
        if self.closed:
            raise RuntimeError("Controller closed")
        if command in ("prepare","execute") and not self.test_enabled():
            raise ValueError("Supervised test is disabled in integration options")
        if command=="cancel":
            if self.runtime is not None:
                await self.runtime.cancel()
            return {"status":"cancelled"}
        if command=="execute":
            # A permit cannot survive an entry reload or restart.
            if self.runtime is None:
                return {"status":"invalid_permit","operation":None}
            result=await self.runtime.execute(actor,data["token"])
        elif command=="prepare":
            runtime=await self.initialize()
            permit=await runtime.prepare(actor,data["target"])
            return {"status":"prepared","token":permit.token,"before":permit.before,
                    "target":permit.target,"expires_in_seconds":60}
        elif command in ("inspect_recovery","review_recovery"):
            runtime=await self.initialize()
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
            self.light_owner=create_owner(self.hass,self.entry,self._grid_sample,lambda:not self.closed)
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
        if command=="cancel":
            if self.closed or not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            if self.light_owner is not None:
                self.light_owner.cancel_pending()
        async with self.action_lock:
            if self.closed or not await administrator(self.hass,actor):
                raise PermissionError("Active administrator required")
            owner=self.lighting()
            if command=="prepare":
                return await owner.prepare(actor)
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
        if self.runtime is not None:
            self.runtime.revoke()
        if self.light_owner is not None:
            self.light_owner.revoke()
        self.automatic_dispatch.stop()
        await self.automatic_dispatch.close()
        async with self.action_lock:
            if self.light_owner is not None:
                await self.light_owner.close()
            async with self.lock:
                if self.runtime is not None:
                    await self.runtime.close()
