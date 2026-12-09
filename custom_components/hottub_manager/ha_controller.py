"""HA ownership of a dormant supervised controller.

No physical command services are registered. Observation setup is independent
of the availability of the physical control source.
"""
import asyncio
from time import monotonic
from homeassistant.helpers.storage import Store
from .actuator_journal import Journal
from .commissioning_gate import CommissioningGate
from .controller_runtime import ControllerRuntime
from .ha_spa_frames import create_frame_provider
from .ha_spa_transport import create_transport
from .source_config import source_config
from .ha_supervised_evidence import administrator,evidence_report
from .spa_transport import reading

async def deny(_actor):
    return None

class ControllerOwner:
    def __init__(self,hass,entry):
        self.hass=hass
        self.entry=entry
        self.journal=Journal(hass,entry.entry_id)
        self.lock=asyncio.Lock()
        self.closed=False
        self.runtime=None
        self.diagnostic_frames=None
        self.powerwall_evidence=None

    async def status(self):
        async with self.lock:
            if self.closed:
                return {"state":"closed","physical_commands_enabled":False}
            try:
                pending=await self.journal.pending()
            except Exception:
                return {"state":"journal_unavailable","physical_commands_enabled":False}
            return {"state":"recovery_required" if pending else "disarmed",
                    "physical_commands_enabled":False}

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
                physical=None
                try:
                    frame=await asyncio.wait_for(self.diagnostic_frames(),5)
                    physical=reading(frame,monotonic())
                except Exception:
                    pass
                grid_sample=None
                # Only the explicit ON-means-connected configuration is supported.
                if self.entry.options.get("outage_inverted") is True:
                    try:
                        if self.powerwall_evidence is None:
                            from .powerwall_evidence import create_powerwall_evidence
                            self.powerwall_evidence=create_powerwall_evidence(self.hass)
                        grid_sample=await self.powerwall_evidence.read(
                            self.entry.options.get("outage_entity"),self.hass.states)
                    except Exception:
                        pass
                _,report=evidence_report(self.hass.states,self.entry.options,entity,physical,admin,now(),grid_sample=grid_sample)
                if self.closed:
                    report["checks"]["controller"]=["Controller closed"]
                    report["all_checks_clear"]=False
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
            entity=source_config(self.entry)["thermostat"]
            frames=create_frame_provider(self.hass,entity,follow_replacements=False)
            transport=create_transport(self.hass,entity,frames,monotonic)
            # Pin the provider before a permit can ever be prepared.
            initial=await transport.read()
            if not initial.available or not initial.fresh or not initial.celsius:
                raise ValueError("Physical source not verified")
            gate=CommissioningGate(Store(self.hass,1,
                f"hottub_manager.{self.entry.entry_id}.commissioning"),entity,monotonic,deny)
            if self.closed:
                raise RuntimeError("Controller owner closed")
            self.runtime=ControllerRuntime(transport,self.journal,gate,deny,monotonic)
            return self.runtime

    async def close(self):
        self.closed=True
        async with self.lock:
            if self.runtime is not None:
                await self.runtime.close()
