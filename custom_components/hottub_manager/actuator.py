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
    pump1: str|None=None
    pump2: str|None=None
    native_mode: str|None=None
    water: float|None=None
    heating: bool|None=None
    thermal_supported: bool=False
    circulation: bool|None=None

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

def packet_native_ready(r):
    """Fresh native thermostat and known heater state, without a numeric probe."""
    return (r.available is True and r.fresh is True and r.celsius is True
            and r.native_mode=="ready" and r.thermal_supported is True
            and type(r.heating) is bool)

def packet_thermal_ready(r):
    """Numeric thermal fields in a fresh Ready packet, not proof of a new probe sample."""
    return (packet_native_ready(r) and type(r.water) in (int,float)
            and isfinite(r.water) and 20<=r.water<=42)

def probe_idle(r):
    """An unchanged-target experiment requires a verified idle spa."""
    return (packet_native_ready(r) and r.heating is False and r.circulation is False
            and r.pump1=="Off" and r.pump2=="Off" and r.step==.5
            and valid(r,r.target) and 28<=r.target<=40)


class PreTransmissionRejected(ValueError):
    """Transport guarantees no command was transmitted."""

class Actuator:
    def __init__(self,transport,journal,authorize,timeout=15):
        self.transport=transport
        self.journal=journal
        self.authorize=authorize
        self.timeout=timeout
        self.lock=asyncio.Lock()
        self.faulted=False

    def _recovery_source_problem(self,record):
        # HA transports expose a durable registry identity. Legacy pending
        # records are retained but cannot be attributed to the current spa.
        source=getattr(self.transport,"source_identity",None)
        if source is not None:
            if record.get("source") is None:
                return "recovery_source_unbound"
            if record["source"]!=source:
                return "recovery_source_changed"
        return None

    async def apply(self,decision,*,expected_before=None,require_thermal=False,require_native=False,reassert=False):
        async with self.lock:
            if not decision.may_write or decision.target is None:
                return Result("observation_or_inhibited")
            if (type(reassert) is not bool or reassert!=(decision.reason=="measurement_probe")
                    or (reassert and (expected_before!=decision.target or require_native is not True))):
                return Result("invalid_probe")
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
            if require_thermal and not packet_thermal_ready(before):
                return Result("physical_thermal_unverified")
            if require_native and not packet_native_ready(before):
                return Result("physical_native_unverified")
            if expected_before is not None and abs(before.target-expected_before)>1e-6:
                return Result("physical_target_changed")
            if reassert and (not probe_idle(before) or abs(before.target-target)>=1e-6):
                return Result("probe_conditions_changed")
            if not reassert and abs(before.target-target)<1e-6:
                return Result("already_set")
            op=uuid4().hex
            # Durable intent must exist before a possible physical write.
            try:
                await self.journal.begin(op,target)
            except asyncio.CancelledError:
                self.faulted=True
                raise
            except Exception:
                # Storage may have accepted the intent before failing. Never
                # proceed or retry from this instance without reconciliation.
                self.faulted=True
                return Result("journal_uncertain",op)
            try:
                if not await self.authorize(decision):
                    await self.journal.complete(op,"not_sent")
                    return Result("authorization_changed",op)
                # Even an ordinary controller decision must not overwrite a
                # competing physical change during the durable intent save.
                latest=await asyncio.wait_for(self.transport.read(),self.timeout)
                if not valid(latest,target) or abs(latest.target-before.target)>1e-6:
                    await self.journal.complete(op,"not_sent")
                    return Result("physical_target_changed",op)
                if require_thermal and not packet_thermal_ready(latest):
                    await self.journal.complete(op,"not_sent")
                    return Result("physical_thermal_unverified",op)
                if require_native and not packet_native_ready(latest):
                    await self.journal.complete(op,"not_sent")
                    return Result("physical_native_unverified",op)
                if reassert and not probe_idle(latest):
                    await self.journal.complete(op,"not_sent")
                    return Result("probe_conditions_changed",op)
                if not await self.authorize(decision):
                    await self.journal.complete(op,"not_sent")
                    return Result("authorization_changed",op)
                try:
                    kwargs={"expected_before":before.target}
                    if require_thermal:
                        kwargs["require_thermal"]=True
                    if require_native:
                        kwargs["require_native"]=True
                    if reassert:
                        kwargs["require_idle"]=True
                    await asyncio.wait_for(self.transport.set_temperature(
                        target,**kwargs),self.timeout)
                except PreTransmissionRejected:
                    await self.journal.complete(op,"not_sent")
                    return Result("pre_transmission_rejected",op)
                after=await asyncio.wait_for(self.transport.wait_readback(op,target),self.timeout)
                if not valid(after,target) or abs(after.target-target)>1e-6:
                    self.faulted=True
                    return Result("unacknowledged",op)
                # Same-target readback cannot prove reception or circulation.
                # Do not replace the acknowledged control history with it.
                outcome="unchanged_observed" if reassert else "acknowledged"
                await self.journal.complete(op,outcome)
                return Result("setpoint_unchanged" if reassert else "acknowledged",op)
            except asyncio.CancelledError:
                self.faulted=True
                raise
            except Exception:
                self.faulted=True
                return Result("write_uncertain",op)

    async def inspect_recovery(self):
        """Read-only reconciliation; never clear a latch or send a command.

        A matching setpoint is evidence of current state, not proof that
        our earlier write succeeded. A mismatch does not prove it failed.
        """
        async with self.lock:
            try:
                record=await self.journal.pending_record()
            except Exception:
                self.faulted=True
                return Result("journal_unavailable")
            if record is None:
                return Result("fault_latched" if self.faulted else "no_pending_operation")
            self.faulted=True
            op,target=record["operation"],record["target"]
            problem=self._recovery_source_problem(record)
            if problem is not None:
                return Result(problem,op)
            try:
                actual=await asyncio.wait_for(self.transport.read(),self.timeout)
                if not valid(actual,target):
                    return Result("recovery_readback_unavailable",op)
                return Result("recovery_target_matches" if abs(actual.target-target)<1e-6
                              else "recovery_target_differs",op)
            except Exception:
                return Result("recovery_readback_unavailable",op)

    async def review_recovery(self,operation,expected_target,actor,authorize_review):
        """Explicit review of a specific pending operation and observed target.

        The caller supplies an independent authenticated authorization check.
        Resolution does not rearm this actuator or send a device command.
        """
        async with self.lock:
            self.faulted=True
            if (not isinstance(actor,str) or not actor.strip()
                    or type(expected_target) not in (int,float)
                    or not isfinite(expected_target)):
                return Result("invalid_recovery_review")
            try:
                record=await self.journal.pending_record()
                if record is None or record["operation"]!=operation:
                    return Result("recovery_operation_changed")
                problem=self._recovery_source_problem(record)
                if problem is not None:
                    return Result(problem,operation)
                if await authorize_review(actor) is not True:
                    return Result("recovery_unauthorized",operation)
                actual=await asyncio.wait_for(self.transport.read(),self.timeout)
                if not valid(actual,record["target"]) or not valid(actual,actual.target):
                    return Result("recovery_readback_unavailable",operation)
                if abs(actual.target-expected_target)>1e-6:
                    return Result("recovery_target_changed",operation)
                if await authorize_review(actor) is not True:
                    return Result("recovery_unauthorized",operation)
                outcome=await self.journal.resolve_reviewed(operation,actual.target,actor)
                return Result(outcome,operation)
            except asyncio.CancelledError:
                raise
            except Exception:
                return Result("recovery_review_uncertain",operation)
