"""Durable flash receipts, source-bound unresolved intent and reviewed recovery."""
from math import isfinite
from .light_flash import eligible

RETENTION=48*3600
MAX_RECEIPTS=512

def number(v):
    return type(v) in (int,float) and isfinite(v)

def identity(v):
    return isinstance(v,str) and 1<=len(v)<=128

def decode(raw):
    if raw is None:
        return {"pending":None,"receipts":{}}
    if not isinstance(raw,dict) or not {"pending","receipts"}<=set(raw) or set(raw)-{"pending","receipts","pending_source","last_review"}:
        raise ValueError("Invalid lighting journal")
    pending,receipts=raw["pending"],raw["receipts"]
    source=raw.get("pending_source")
    if (not isinstance(receipts,dict) or len(receipts)>MAX_RECEIPTS or
            any(not identity(k) or not number(v) or v<0 for k,v in receipts.items()) or
            (pending is not None and (not identity(pending) or pending not in receipts)) or
            (source is not None and (not identity(source) or pending is None))):
        raise ValueError("Invalid lighting journal")
    result={"pending":pending,"receipts":dict(receipts)}
    if source is not None:
        result["pending_source"]=source
    review=raw.get("last_review")
    if review is not None:
        if (not isinstance(review,dict) or set(review)!={"event","actor","observed","at","source"}
                or not all(identity(review[k]) for k in ("event","actor","source"))
                or type(review["observed"]) is not bool or not number(review["at"]) or review["at"]<0):
            raise ValueError("Invalid lighting recovery review")
        result["last_review"]=dict(review)
    return result

class FlashJournal:
    def __init__(self,store):
        self.store=store
        self.data=None
        self.uncertain=False

    async def load(self):
        if self.uncertain:
            raise RuntimeError("Lighting journal requires reload and review")
        if self.data is None:
            self.data=decode(await self.store.async_load())

    async def save(self,data):
        data=decode(data)
        try:
            await self.store.async_save(data)
        except BaseException:
            self.uncertain=True
            raise
        self.data=data

    async def pending(self):
        await self.load()
        return self.data["pending"] is not None

    async def record(self):
        await self.load()
        if self.data["pending"] is None:
            return None
        return {"event":self.data["pending"],"source":self.data.get("pending_source")}

    async def begin(self,request,now):
        await self.load()
        if not eligible(request,now) or await self.pending():
            raise ValueError("Invalid or unresolved flash")
        # Reject time reversal rather than retire receipts using a bad clock.
        if any(v>now for v in self.data["receipts"].values()):
            raise ValueError("Lighting journal clock moved backwards")
        rows={k:v for k,v in self.data["receipts"].items() if now-v<=RETENTION}
        if request.event_id in rows:
            return False
        if len(rows)>=MAX_RECEIPTS:
            raise ValueError("Lighting receipt capacity reached")
        rows[request.event_id]=now
        data={**self.data,"pending":request.event_id,"receipts":rows}
        if request.source is not None:
            data["pending_source"]=request.source
        await self.save(data)
        return True

    async def complete(self,event_id,outcome):
        await self.load()
        if outcome not in ("confirmed_sequence","not_sent") or self.data["pending"]!=event_id:
            raise ValueError("Unexpected lighting completion")
        data={**self.data,"pending":None}
        data.pop("pending_source",None)
        await self.save(data)

    async def resolve_reviewed(self,event_id,source,actor,observed,now):
        """Consume the pending record only; never send a compensating edge."""
        await self.load()
        if (not identity(source) or not identity(actor) or type(observed) is not bool
                or not number(now) or self.data["pending"]!=event_id
                or self.data.get("pending_source")!=source
                or not identity(event_id) or now<self.data["receipts"][event_id]):
            raise ValueError("Lighting recovery record or source changed")
        data={**self.data,"pending":None,"last_review":{"event":event_id,"actor":actor,
            "observed":observed,"at":now,"source":source}}
        data.pop("pending_source",None)
        await self.save(data)
