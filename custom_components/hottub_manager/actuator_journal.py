"""Local durable single-operation journal; unresolved writes require review."""
from homeassistant.helpers.storage import Store

class Journal:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.actuator")
        self.loaded=False
        self.record=None

    async def pending(self):
        if not self.loaded:
            raw=await self.store.async_load()
            if raw is not None:
                if not isinstance(raw,dict) or "pending" not in raw:
                    raise ValueError("Invalid actuator journal")
                self.record=raw["pending"]
            self.loaded=True
        return self.record is not None

    async def begin(self,operation,target):
        if await self.pending():
            raise RuntimeError("Unresolved operation")
        record={"operation":operation,"target":target}
        await self.store.async_save({"pending":record})
        self.record=record

    async def complete(self,operation,outcome):
        if outcome not in ("acknowledged","not_sent") or self.record is None or self.record["operation"]!=operation:
            raise RuntimeError("Unexpected completion")
        await self.store.async_save({"pending":None,"last_operation":operation,"outcome":outcome})
        self.record=None
