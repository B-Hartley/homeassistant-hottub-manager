"""Durable flash event receipts and unresolved intent, no recovery writes."""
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
    if not isinstance(raw,dict) or set(raw)!={"pending","receipts"}:
        raise ValueError("Invalid lighting journal")
    pending,receipts=raw["pending"],raw["receipts"]
    if (not isinstance(receipts,dict) or len(receipts)>MAX_RECEIPTS or
            any(not identity(k) or not number(v) or v<0 for k,v in receipts.items()) or
            (pending is not None and (not identity(pending) or pending not in receipts))):
        raise ValueError("Invalid lighting journal")
    return {"pending":pending,"receipts":dict(receipts)}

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
        await self.save({"pending":request.event_id,"receipts":rows})
        return True

    async def complete(self,event_id,outcome):
        await self.load()
        if outcome not in ("confirmed_sequence","not_sent") or self.data["pending"]!=event_id:
            raise ValueError("Unexpected lighting completion")
        await self.save({"pending":None,"receipts":self.data["receipts"]})
