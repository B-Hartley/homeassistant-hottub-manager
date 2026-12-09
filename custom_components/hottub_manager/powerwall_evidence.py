"""Read-only Powerwall evidence via a bounded fresh grid-status API request."""
import asyncio
from time import monotonic

class PowerwallEvidence:
    def __init__(self,resolve,connected,clock=monotonic):
        self.resolve=resolve
        self.connected=connected
        self.clock=clock
        self.lock=asyncio.Lock()

    async def read(self,entity,states):
        async with self.lock:
            try:
                source=self.resolve(entity)
                if source is None:
                    return None
                entry,api,coordinator=source
                if coordinator.last_update_success is not True:
                    return None
                started=self.clock()
                status=await asyncio.wait_for(api.get_grid_status(),5)
                current=self.resolve(entity)
                if current is None or any(a is not b for a,b in zip(source,current)):
                    return None
                age=self.clock()-started
                state=states.get(entity)
                if not 0<=age<=5 or coordinator.last_update_success is not True:
                    return None
                # Transitional grid states deliberately do not qualify.
                if status is not self.connected or state is None or state.state!="on":
                    return None
                return {"entity":entity,"status":"fresh","age_seconds":age,
                        "method":"powerwall_direct_grid_status"}
            except Exception:
                return None

def create_powerwall_evidence(hass):
    from homeassistant.helpers import entity_registry as er
    from homeassistant.config_entries import ConfigEntryState
    from tesla_powerwall import GridStatus
    registry=er.async_get(hass)
    def resolve(entity_id):
        if not isinstance(entity_id,str) or not entity_id.startswith("binary_sensor."):
            return None
        entity=registry.async_get(entity_id)
        if entity is None or entity.platform!="powerwall":
            return None
        entry=hass.config_entries.async_get_entry(entity.config_entry_id)
        if entry is None or entry.domain!="powerwall" or entry.state!=ConfigEntryState.LOADED:
            return None
        data=entry.runtime_data
        if not isinstance(data,dict) or data.get("api_changed") is not False:
            return None
        base=data.get("base_info")
        if base is None or entity.unique_id!=f"{base.gateway_din}_grid_status":
            return None
        api=data.get("api_instance")
        coordinator=data.get("coordinator")
        if api is None or coordinator is None:
            return None
        return entry,api,coordinator
    return PowerwallEvidence(resolve,GridStatus.CONNECTED)
