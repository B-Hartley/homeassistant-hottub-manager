"""Commissioning-gated, serialized temperature adapter.

Not registered with HA or connected to the observer. A transport must supply
fresh device readback, not optimistic service state. Never retry blindly.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from uuid import uuid4

@dataclass(frozen=True)
class Reading:
    target: float
    minimum: float
    maximum: float
    step: float
    available: bool
    fresh: bool
    celsius: bool

@dataclass(frozen=True)
class Result:
    status: str
    operation: str|None=None

def valid(r,target):
    return (r.available and r.fresh and r.celsius
            and all(type(v) in (int,float) and isfinite(v) for v in
                    (r.target,r.minimum,r.maximum,r.step,target))
            and 0<r.step<=2 and r.minimum<=r.target<=r.maximum
            and r.minimum<=target<=min(r.maximum,40)
            and abs((target-r.minimum)/r.step-round((target-r.minimum)/r.step))<1e-6)

class Actuator:
    def __init__(self,transport,journal,authorize,timeout=15):
        self.transport=transport
        self.journal=journal
        self.authorize=authorize
        self.timeout=timeout
        self.lock=asyncio.Lock()
        self.faulted=False

    async def apply(self,decision,*,expected_before=None):
        async with self.lock:
            if not decision.may_write or decision.target is None:
                return Result("observation_or_inhibited")
            if self.faulted:
                return Result("fault_latched")
            try:
                pending=await self.journal.pending()
            except Exception:
                self.faulted=True
                return Result("journal_unavailable")
            if pending:
                self.faulted=True
                return Result("unresolved_operation")
            if not await self.authorize(decision):
                return Result("authorization_changed")
            target=decision.target
            try:
                before=await asyncio.wait_for(self.transport.read(),self.timeout)
            except Exception:
                return Result("read_failed")
            if not valid(before,target):
                return Result("invalid_or_unavailable")
            if expected_before is not None and abs(before.target-expected_before)>1e-6:
                return Result("physical_target_changed")
            if abs(before.target-target)<1e-6:
                return Result("already_set")
            op=uuid4().hex
            # Durable intent must exist before a possible physical write.
            try:
                await self.journal.begin(op,target)
            except asyncio.CancelledError:
                self.faulted=True
                raise
            except Exception:
                self.faulted=True
                return Result("journal_unavailable",op)
            try:
                if not await self.authorize(decision):
                    await self.journal.complete(op,"not_sent")
                    return Result("authorization_changed",op)
                # Recheck every write, including ordinary automated decisions.
                # A manual change while the durable intent was being saved
                # must not be overwritten using the earlier observation.
                latest=await asyncio.wait_for(self.transport.read(),self.timeout)
                if not valid(latest,target) or abs(latest.target-before.target)>1e-6:
                    await self.journal.complete(op,"not_sent")
                    return Result("physical_target_changed",op)
                if not await self.authorize(decision):
                    await self.journal.complete(op,"not_sent")
                    return Result("authorization_changed",op)
                await asyncio.wait_for(self.transport.set_temperature(target),self.timeout)
                after=await asyncio.wait_for(self.transport.wait_readback(op,target),self.timeout)
                if not valid(after,target) or abs(after.target-target)>1e-6:
                    self.faulted=True
                    return Result("unacknowledged",op)
                await self.journal.complete(op,"acknowledged")
                return Result("acknowledged",op)
            except asyncio.CancelledError:
                self.faulted=True
                raise
            except Exception:
                self.faulted=True
                return Result("write_uncertain",op)

    async def reconcile(self,operation,actor,expected_target,review_authorize):
        """Read-only, explicitly reviewed resolution; never send or replay a write.

        The caller must authenticate the actor and independently establish that
        no previous command is still in flight and automatic writers are stopped.
        A successful review clears this actuator's latch but does not commission it.
        """
        async with self.lock:
            if (not isinstance(operation,str) or not operation or
                    not isinstance(actor,str) or not actor or
                    type(expected_target) not in (int,float) or not isfinite(expected_target)):
                return Result("invalid_review")
            try:
                record=await self.journal.inspect_pending()
                if record is None or record["operation"]!=operation:
                    return Result("review_operation_changed")
                if await review_authorize(actor,operation) is not True:
                    return Result("review_not_authorized")
                reading=await asyncio.wait_for(self.transport.read(),self.timeout)
                if not valid(reading,expected_target) or abs(reading.target-expected_target)>1e-6:
                    return Result("physical_target_changed",operation)
                if await review_authorize(actor,operation) is not True:
                    return Result("review_not_authorized",operation)
                await self.journal.reconcile(operation,reading.target,actor)
            except asyncio.CancelledError:
                self.faulted=True
                raise
            except Exception:
                self.faulted=True
                return Result("review_failed",operation)
            self.faulted=False
            return Result("manually_reconciled",operation)
