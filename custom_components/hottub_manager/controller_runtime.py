"""Serialized controller lifecycle. No independent HA writer registration.

Own exactly one supervised harness and its actuator/journal. Revocation is
synchronous; close drains in-flight work before the caller replaces sources.
"""
import asyncio
from dataclasses import dataclass
from .actuator import Result,valid,packet_thermal_ready
from .policy import Decision
from .target_program import TargetProgram
from .observation_cycle import ProgramSnapshot
from .supervised_test import SupervisedTest

@dataclass(frozen=True)
class AcknowledgedDemand:
    """A same-runtime command history, never permission to restore or retry."""
    operation: str
    target: float
    source: str

class ControllerRuntime:
    def __init__(self,transport,journal,gate,evidence,clock,*,program_reader=None,program_current=None,
                 program_status=None):
        self.gate=gate
        self.closed=False
        self.lock=asyncio.Lock()
        self.generation=0
        self.active_generation=None
        self.supervised=SupervisedTest(transport,journal,self._evidence,clock)
        self.evidence=evidence
        self.journal=journal
        self.transport=transport
        self.clock=clock
        self.program_reader=program_reader
        self.program_current=program_current
        self.program_status=program_status
        self.refresh_deadline=None
        self._program_withdrawn=False
        self.automatic_baseline=None
        self.automatic_gate_stamp=None
        self.automatic_program=None
        self.supervised_pass=None
        self.acknowledged_demand=None
        self.demand_state="none"
        self.external_target=None
        # One actuator, fault latch and journal for both execution paths.
        self.supervised.actuator.authorize=self._authorize_decision

    def _revoke_automatic(self):
        self.gate.disarm()
        self.automatic_baseline=None
        self.automatic_gate_stamp=None
        self.supervised_pass=None
        self.refresh_deadline=None
        self._withhold_demand()

    def _withhold_demand(self):
        if self.acknowledged_demand is None:
            return
        if self.supervised.actuator.faulted:
            self.demand_state="uncertain"
        elif (self.acknowledged_demand.target>28
                and self.demand_state not in ("external_override","uncertain")):
            self.demand_state="review_required"

    def _record_demand(self,operation,target,*,authorized):
        previous=self.acknowledged_demand
        if operation is None and previous is not None:
            operation=previous.operation
        if not isinstance(operation,str) or not operation:
            return
        source=getattr(self.transport,"source_identity",self.gate.source)
        self.acknowledged_demand=AcknowledgedDemand(operation,target,source)
        self.external_target=None
        self.demand_state=("standby" if target==28 else "owned" if authorized else "review_required")

    def demand_status(self):
        """Keep acknowledged history visible after authority has been revoked."""
        record=self.acknowledged_demand
        return {"state":self.demand_state,
                "last_acknowledged_target":record.target if record is not None else None,
                "operation":record.operation if record is not None else None,
                "source":record.source if record is not None else None,
                "external_target":self.external_target,
                "observation_deferred":self.refresh_deadline is not None,
                "review_required":self.demand_state in ("review_required","uncertain"),
                "cleanup_authorized":False}

    def revoke(self):
        """Invalidate pending and in-flight permission before waiting for locks."""
        self.generation+=1
        self.supervised.permit=None
        self._revoke_automatic()

    def dispatch_ticket(self):
        """Identity of the current automatic arm, for queued observation work."""
        if self.closed or self.automatic_baseline is None or self.automatic_gate_stamp is None:
            return None
        return (self.generation,self.automatic_gate_stamp)

    def _automatic_authority_current(self):
        return (self.dispatch_ticket() is not None
                and self.gate.permission_current(self.automatic_gate_stamp))

    def transmission_current(self):
        """Synchronous final-boundary check; independent evidence is checked earlier."""
        if self.closed or self.active_generation is None or self.active_generation!=self.generation:
            return False
        if self.automatic_program is not None:
            program=self.automatic_program
            if (not self._automatic_authority_current()
                    or self.automatic_baseline!=program.before or not program.usable(self.clock())):
                return False
            if self._program_current(program):
                return self._automatic_authority_current()
            self._note_program_withdrawn()
            return False
        permit=self.supervised.executing
        return permit is not None and self.clock()<permit.expires

    def _program_current(self,program):
        """Never await between verifying the observer's intent and service entry."""
        try:
            return self.program_current is not None and self.program_current(program) is True
        except Exception:
            return False

    def _observation_can_defer(self,*,allow_ready=False):
        """Bound a normal refresh without retaining its withdrawn program."""
        try:
            snapshot=self.program_status() if self.program_status is not None else None
            if not isinstance(snapshot,ProgramSnapshot) or snapshot.source!=self.gate.source:
                return False
            now=self.clock()
            if self.refresh_deadline is not None and now>=self.refresh_deadline:
                return False
            if snapshot.may_defer(now,self.gate.source):
                if self.refresh_deadline is None:
                    self.refresh_deadline=snapshot.deadline
                # Consecutive refreshes cannot renew a suspended owner's wait.
                return now<self.refresh_deadline
            program=snapshot.program
            if (allow_ready and snapshot.status=="ready" and isinstance(program,TargetProgram)
                    and program.source==self.gate.source
                    and program.before==self.automatic_baseline
                    and program.usable(now) and self._program_current(program)):
                self.refresh_deadline=None
                return True
        except Exception:
            pass
        return False

    def _note_program_withdrawn(self):
        # Record the cause at the authorization boundary. A physical packet or
        # native-mode rejection must not be mistaken for a planning refresh.
        if self._observation_can_defer(allow_ready=True):
            self._program_withdrawn=True

    async def _defer_unsent(self,result,program,generation):
        """Only a proven-unsent command may wait for a completed observation."""
        if (result.status not in ("authorization_changed","pre_transmission_rejected")
                or not self._program_withdrawn
                or not self._automatic_authority_current() or generation!=self.generation
                or self.automatic_baseline!=program.before
                or self.supervised.actuator.faulted
                or not self._observation_can_defer(allow_ready=True)):
            return False
        if await self.journal.pending() or not await self.gate.permits():
            return False
        actual=await asyncio.wait_for(self.transport.read(),15)
        return (self._automatic_authority_current() and generation==self.generation
                and self.automatic_baseline==program.before
                and valid(actual,program.before) and actual.native_mode=="ready"
                and actual.target==program.before
                and self._observation_can_defer(allow_ready=True))

    async def _program(self):
        try:
            if self.refresh_deadline is not None and self.clock()>=self.refresh_deadline:
                return None
            p=await self.program_reader() if self.program_reader is not None else None
            if (isinstance(p,TargetProgram) and p.usable(self.clock())
                    and p.source==self.gate.source and self._program_current(p)):
                self.refresh_deadline=None
                return p
        except Exception:
            pass
        return None

    async def _authorize_decision(self,decision):
        program=self.automatic_program
        if program is None:
            return await self.supervised._authorize(decision)
        generation=self.active_generation
        if (not self._automatic_authority_current() or generation!=self.generation
                or self.automatic_baseline!=program.before
                or decision.target!=program.target or decision.reason!=program.reason):
            return False
        if not await self.gate.permits():
            return False
        latest=await self._program()
        permission_current=(self._automatic_authority_current() and generation==self.generation
                and self.automatic_baseline==program.before
                and program.usable(self.clock()))
        if permission_current and (latest!=program or not self._program_current(program)):
            self._note_program_withdrawn()
            return False
        return permission_current and latest==program and self._automatic_authority_current()

    async def arm_automatic(self,actor):
        """Internal acceptance path only; never invoked by HA services yet."""
        async with self.lock:
            if self.closed or self.supervised_pass is None or self.supervised_pass[0]!=actor:
                return False
            generation=self.generation
            before=self.supervised_pass[1]
            self.gate.disarm()
            self.automatic_baseline=None
            self.automatic_gate_stamp=None
            self.refresh_deadline=None
            self._withhold_demand()
            await self.supervised.cancel()
            try:
                p=await self._program()
                if (p is None or p.before!=before or self.supervised.actuator.faulted
                        or await self.journal.pending()):
                    return False
                actual=await asyncio.wait_for(self.transport.read(),15)
                if not valid(actual,before) or not packet_thermal_ready(actual) or actual.target!=before:
                    return False
                if not await self.gate.arm(actor):
                    return False
                stamp=self.gate.permission_stamp()
                latest=await self._program()
                actual=await asyncio.wait_for(self.transport.read(),15)
                if (self.closed or generation!=self.generation or latest!=p
                        or not self.gate.permission_current(stamp)
                        or not p.usable(self.clock()) or not self._program_current(p)
                        or not valid(actual,before)
                        or not packet_thermal_ready(actual) or actual.target!=before
                        or not self.gate.permission_current(stamp)):
                    self._revoke_automatic()
                    return False
                self.automatic_gate_stamp=stamp
                self.automatic_baseline=before
                self._record_demand(self.supervised_pass[2],before,authorized=True)
                return True
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                self._revoke_automatic()
                return False

    async def run_automatic(self,*,expected_ticket=None):
        """Apply at most one current target with the shared actuator.

        Queued observation notifications are tied to a specific automatic arm.
        Installed HA still deliberately cannot arm its gate.
        """
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            if self.automatic_baseline is None:
                return Result("automatic_disarmed")
            if expected_ticket is not None and expected_ticket!=self.dispatch_ticket():
                return Result("automatic_request_superseded")
            generation=self.generation
            try:
                if not self._automatic_authority_current() or not await self.gate.permits():
                    self._revoke_automatic()
                    return Result("authorization_changed")
                baseline=self.automatic_baseline
                if not self._automatic_authority_current() or generation!=self.generation:
                    self._revoke_automatic()
                    return Result("authorization_changed")
                if self._observation_can_defer():
                    return Result("awaiting_observation")
                actual=await asyncio.wait_for(self.transport.read(),15)
                if not valid(actual,baseline) or actual.native_mode!="ready":
                    self._revoke_automatic()
                    return Result("automatic_source_unverified")
                if actual.target!=baseline:
                    self.demand_state="external_override"
                    self.external_target=actual.target
                    self._revoke_automatic()
                    return Result("external_target_changed")
                p=await self._program()
                if p is None:
                    if self._observation_can_defer():
                        return Result("awaiting_observation")
                    self._revoke_automatic()
                    return Result("program_unavailable")
                if p.before!=actual.target:
                    return Result("awaiting_observation")
                if p.requires_thermal and not packet_thermal_ready(actual):
                    self._revoke_automatic()
                    return Result("automatic_source_unverified")
                if not self._automatic_authority_current() or generation!=self.generation:
                    self._revoke_automatic()
                    return Result("authorization_changed")
                self.automatic_program=p
                self.active_generation=generation
                self._program_withdrawn=False
                result=await self.supervised.actuator.apply(
                    Decision(p.target,p.reason,True),expected_before=p.before,
                    require_thermal=p.requires_thermal)
                if result.status in ("acknowledged","already_set"):
                    authorized=self._automatic_authority_current() and generation==self.generation
                    if not authorized:
                        self._revoke_automatic()
                    self._record_demand(result.operation,p.target,authorized=authorized)
                    if authorized:
                        self.automatic_baseline=p.target
                else:
                    if await self._defer_unsent(result,p,generation):
                        return Result("awaiting_observation",result.operation)
                    if self.supervised.actuator.faulted:
                        self.demand_state="uncertain"
                    self._revoke_automatic()
                return result
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                self._revoke_automatic()
                return Result("automatic_error")
            finally:
                self.active_generation=None
                self.automatic_program=None
                self._program_withdrawn=False

    async def _evidence(self,actor):
        generation=self.generation
        if self.closed or generation!=self.active_generation:
            return None
        result=await self.evidence(actor)
        return result if not self.closed and generation==self.generation else None

    async def prepare(self,actor,target):
        async with self.lock:
            if self.closed:
                raise RuntimeError("Controller closed")
            self._revoke_automatic()
            generation=self.generation
            self.active_generation=generation
            try:
                permit=await self.supervised.prepare(actor,target)
                if self.closed or generation!=self.generation:
                    await self.supervised.cancel()
                    raise RuntimeError("Controller revoked")
                return permit
            finally:
                self.active_generation=None

    async def execute(self,actor,token):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            self.active_generation=self.generation
            permit=self.supervised.permit
            try:
                result=await self.supervised.execute(actor,token)
                if (result.status=="acknowledged" and permit is not None
                        and not self.closed and self.active_generation==self.generation):
                    self.supervised_pass=(actor,permit.target,result.operation)
                return result
            finally:
                self.active_generation=None

    async def cancel(self):
        # Revoke an in-flight authorization before waiting for its lock.
        self.revoke()
        async with self.lock:
            await self.supervised.cancel()

    async def inspect_recovery(self):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            await self.supervised.cancel()
            return await self.supervised.actuator.inspect_recovery()

    async def review_recovery(self,operation,target,actor,authorize):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            await self.supervised.cancel()
            generation=self.generation
            async def current(identity):
                return (not self.closed and generation==self.generation
                        and await authorize(identity) is True
                        and not self.closed and generation==self.generation)
            return await self.supervised.actuator.review_recovery(operation,target,actor,current)

    async def close(self):
        self.closed=True
        self.revoke()
        async with self.lock:
            await self.supervised.cancel()
