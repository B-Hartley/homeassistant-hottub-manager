"""Local durable single-operation journal; unresolved writes require review."""
from homeassistant.helpers.storage import Store
from math import isfinite

def valid_source(source):
    return isinstance(source,str) and len(source)==64 and all(c in '0123456789abcdef' for c in source)

def validate_record(record):
    if (not isinstance(record,dict) or not isinstance(record.get('operation'),str)
            or not record['operation'] or type(record.get('target')) not in (int,float)
            or not isfinite(record['target']) or not 28<=record['target']<=40
            or abs(record['target']*2-round(record['target']*2))>1e-6
            or set(record)-{'operation','target','source'}
            or ('source' in record and not valid_source(record['source']))):
        raise ValueError('Invalid pending actuator record')
    return dict(record)

def validate_acknowledgement(record):
    """An acknowledgement records its original source, never current authority."""
    record=validate_record(record)
    if not valid_source(record.get("source")):
        raise ValueError("Invalid acknowledged actuator source")
    return record

class Journal:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.actuator")
        self.loaded=False
        self.record=None
        self.acknowledged=None
        self.source=None
        self.uncertain=False

    def bind_source(self,source):
        if not valid_source(source) or (self.source is not None and self.source!=source):
            raise ValueError("Actuator journal source changed")
        self.source=source

    async def _save(self,data):
        try:
            await self.store.async_save(data)
        except BaseException:
            # A disk commit may precede an exception or cancellation. Do not
            # reuse the cached record until a new instance reloads storage.
            self.uncertain=True
            raise

    async def pending(self):
        if self.uncertain:
            raise RuntimeError("Actuator journal requires reload and review")
        if not self.loaded:
            raw=await self.store.async_load()
            if raw is not None:
                if not isinstance(raw,dict) or "pending" not in raw:
                    raise ValueError("Invalid actuator journal")
                record=None if raw["pending"] is None else validate_record(raw["pending"])
                acknowledged=raw.get("last_acknowledged")
                acknowledged=(None if acknowledged is None
                              else validate_acknowledgement(acknowledged))
                # Do not publish partially validated storage to another read.
                self.record,self.acknowledged=record,acknowledged
            self.loaded=True
        return self.record is not None

    async def pending_record(self):
        return dict(self.record) if await self.pending() else None

    async def acknowledged_record(self):
        """Last confirmed command, not current physical state or permission.

        Older stores do not contain its target; never reconstruct that missing
        history from an unrelated pending or reviewed operation.
        """
        await self.pending()
        return dict(self.acknowledged) if self.acknowledged is not None else None

    async def begin(self,operation,target):
        if await self.pending():
            raise RuntimeError("Unresolved operation")
        if not valid_source(self.source):
            raise ValueError("Verified actuator source required")
        record=validate_record({"operation":operation,"target":target,"source":self.source})
        await self._save({"pending":record,"last_acknowledged":self.acknowledged})
        self.record=record

    async def complete(self,operation,outcome):
        await self.pending()
        if outcome not in ("acknowledged","not_sent","unchanged_observed") or self.record is None or self.record["operation"]!=operation:
            raise RuntimeError("Unexpected completion")
        acknowledged=self.acknowledged
        if outcome=="acknowledged":
            if not valid_source(self.source) or self.record.get("source")!=self.source:
                raise ValueError("Acknowledged actuator source changed or unbound")
            acknowledged=validate_acknowledgement(self.record)
        # Clear pending intent and retain its confirmed target in the same save.
        # A failed or cancelled save still latches uncertainty until reload.
        await self._save({"pending":None,"last_operation":operation,"outcome":outcome,
                          "source":self.record.get("source"),"last_acknowledged":acknowledged})
        self.record=None
        self.acknowledged=acknowledged

    async def resolve_reviewed(self,operation,observed_target,actor):
        """Archive the observed outcome, not an inferred command acknowledgement."""
        record=await self.pending_record()
        if (record is None or record["operation"]!=operation
                or not isinstance(actor,str) or not actor.strip()
                or not valid_source(self.source) or record.get("source")!=self.source):
            raise ValueError("Invalid recovery review")
        validate_record({"operation":operation,"target":observed_target})
        outcome=("reviewed_target_matches" if abs(record["target"]-observed_target)<1e-6
                 else "reviewed_target_differs")
        await self._save({"pending":None,"last_operation":operation,
            "outcome":outcome,"requested_target":record["target"],
            "observed_target":observed_target,"reviewed_by":actor,"source":self.source,
            "last_acknowledged":self.acknowledged})
        self.record=None
        return outcome
