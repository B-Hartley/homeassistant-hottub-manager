"""Local durable single-operation journal; unresolved writes require review."""
from homeassistant.helpers.storage import Store
from math import isfinite

def validate_record(record):
    if (not isinstance(record,dict) or not isinstance(record.get('operation'),str)
            or not record['operation'] or type(record.get('target')) not in (int,float)
            or not isfinite(record['target']) or not 28<=record['target']<=40
            or abs(record['target']*2-round(record['target']*2))>1e-6):
        raise ValueError('Invalid pending actuator record')
    return dict(record)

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
                self.record=None if raw["pending"] is None else validate_record(raw["pending"])
            self.loaded=True
        return self.record is not None

    async def pending_record(self):
        return dict(self.record) if await self.pending() else None

    async def begin(self,operation,target):
        if await self.pending():
            raise RuntimeError("Unresolved operation")
        record=validate_record({"operation":operation,"target":target})
        await self.store.async_save({"pending":record})
        self.record=record

    async def complete(self,operation,outcome):
        if outcome not in ("acknowledged","not_sent") or self.record is None or self.record["operation"]!=operation:
            raise RuntimeError("Unexpected completion")
        await self.store.async_save({"pending":None,"last_operation":operation,"outcome":outcome})
        self.record=None

    async def resolve_reviewed(self,operation,observed_target,actor):
        """Archive the observed outcome, not an inferred command acknowledgement."""
        record=await self.pending_record()
        if (record is None or record["operation"]!=operation
                or not isinstance(actor,str) or not actor.strip()):
            raise ValueError("Invalid recovery review")
        validate_record({"operation":operation,"target":observed_target})
        outcome=("reviewed_target_matches" if abs(record["target"]-observed_target)<1e-6
                 else "reviewed_target_differs")
        await self.store.async_save({"pending":None,"last_operation":operation,
            "outcome":outcome,"requested_target":record["target"],
            "observed_target":observed_target,"reviewed_by":actor})
        self.record=None
        return outcome
