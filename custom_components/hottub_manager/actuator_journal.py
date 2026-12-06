"""Local durable single-operation journal; unresolved writes require review."""
from homeassistant.helpers.storage import Store
from math import isfinite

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
                record=raw["pending"]
                if record is not None and (not isinstance(record,dict)
                        or not isinstance(record.get("operation"),str) or not record["operation"]
                        or type(record.get("target")) not in (int,float)
                        or not isfinite(record["target"]) or not 10<=record["target"]<=40):
                    raise ValueError("Invalid pending operation")
                self.record=record
            self.loaded=True
        return self.record is not None

    async def begin(self,operation,target):
        if await self.pending():
            raise RuntimeError("Unresolved operation")
        record={"operation":operation,"target":target}
        self.record=record
        try:
            await self.store.async_save({"pending":record})
        except BaseException:
            # Keep the in-memory fault visible even when durability is uncertain.
            # No command can be sent after this failure.
            raise

    async def complete(self,operation,outcome):
        if outcome not in ("acknowledged","not_sent") or self.record is None or self.record["operation"]!=operation:
            raise RuntimeError("Unexpected completion")
        await self.store.async_save({"pending":None,"last_operation":operation,"outcome":outcome})
        self.record=None

    async def inspect_pending(self):
        await self.pending()
        return dict(self.record) if self.record is not None else None

    async def reconcile(self,operation,observed,actor):
        """Record reviewed current state, never assert the old write succeeded."""
        if (not await self.pending() or self.record["operation"]!=operation
                or not isinstance(actor,str) or not actor
                or type(observed) not in (int,float) or not isfinite(observed)
                or not 10<=observed<=40):
            raise ValueError("Invalid reconciliation")
        await self.store.async_save({"pending":None,"last_operation":operation,
            "outcome":"manually_reconciled","requested_target":self.record["target"],
            "observed_target":observed,"reviewed_by":actor})
        self.record=None
