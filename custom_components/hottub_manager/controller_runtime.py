"""Serialized controller lifecycle. No HA registration or autonomous scheduler.

Own exactly one supervised harness and its actuator/journal. Revocation is
synchronous; close drains in-flight work before the caller replaces sources.
"""
import asyncio
from .actuator import Result,valid,packet_thermal_ready
from .policy import Decision
from .target_program import TargetProgram
from .supervised_test import SupervisedTest

class ControllerRuntime:
    def __init__(self,transport,journal,gate,evidence,clock,*,program_reader=None,program_current=None):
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
        self.automatic_baseline=None
        self.automatic_program=None
        self.supervised_pass=None
        # One actuator, fault latch and journal for both execution paths.
        self.supervised.actuator.authorize=self._authorize_decision

    def _revoke_automatic(self):
        self.gate.disarm()
        self.automatic_baseline=None
        self.supervised_pass=None

    def revoke(self):
        """Invalidate pending and in-flight permission before waiting for locks."""
        self.generation+=1
        self.supervised.permit=None
        self._revoke_automatic()

    def transmission_current(self):
        """Synchronous final-boundary check; independent evidence is checked earlier."""
        if self.closed or self.active_generation is None or self.active_generation!=self.generation:
            return False
        if self.automatic_program is not None:
            return (self.automatic_baseline==self.automatic_program.before
                    and self.automatic_program.usable(self.clock())
                    and self._program_current(self.automatic_program))
        permit=self.supervised.executing
        return permit is not None and self.clock()<permit.expires

    def _program_current(self,program):
        """Never await between verifying the observer's intent and service entry."""
        try:
            return self.program_current is not None and self.program_current(program) is True
        except Exception:
            return False

    async def _program(self):
        try:
            p=await self.program_reader() if self.program_reader is not None else None
            if (isinstance(p,TargetProgram) and p.usable(self.clock())
                    and p.source==self.gate.source and self._program_current(p)):
                return p
        except Exception:
            pass
        return None

    async def _authorize_decision(self,decision):
        program=self.automatic_program
        if program is None:
            return await self.supervised._authorize(decision)
        generation=self.active_generation
        if (self.closed or generation!=self.generation
                or self.automatic_baseline!=program.before
                or decision.target!=program.target or decision.reason!=program.reason):
            return False
        if not await self.gate.permits():
            return False
        latest=await self._program()
        return (not self.closed and generation==self.generation
                and self.automatic_baseline==program.before
                and latest==program and program.usable(self.clock())
                and self._program_current(program))

    async def arm_automatic(self,actor):
        """Internal acceptance path only; never invoked by HA services yet."""
        async with self.lock:
            if self.closed or self.supervised_pass is None or self.supervised_pass[0]!=actor:
                return False
            generation=self.generation
            before=self.supervised_pass[1]
            self.gate.disarm()
            self.automatic_baseline=None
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
                latest=await self._program()
                actual=await asyncio.wait_for(self.transport.read(),15)
                if (self.closed or generation!=self.generation or latest!=p
                        or not p.usable(self.clock()) or not self._program_current(p)
                        or not valid(actual,before)
                        or not packet_thermal_ready(actual) or actual.target!=before):
                    self._revoke_automatic()
                    return False
                self.automatic_baseline=before
                return True
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                self._revoke_automatic()
                return False

    async def run_automatic(self):
        """Apply at most one current target with the shared actuator.

        Only for a future explicitly commissioned scheduler. Installed HA
        deliberately cannot arm and never invokes this method.
        """
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            if self.automatic_baseline is None:
                return Result("automatic_disarmed")
            generation=self.generation
            try:
                if not await self.gate.permits():
                    self._revoke_automatic()
                    return Result("authorization_changed")
                baseline=self.automatic_baseline
                if baseline is None or generation!=self.generation:
                    return Result("authorization_changed")
                actual=await asyncio.wait_for(self.transport.read(),15)
                if not valid(actual,baseline) or actual.native_mode!="ready":
                    self._revoke_automatic()
                    return Result("automatic_source_unverified")
                if actual.target!=baseline:
                    self._revoke_automatic()
                    return Result("external_target_changed")
                p=await self._program()
                if p is None:
                    self._revoke_automatic()
                    return Result("program_unavailable")
                if p.before!=actual.target:
                    return Result("awaiting_observation")
                if p.requires_thermal and not packet_thermal_ready(actual):
                    self._revoke_automatic()
                    return Result("automatic_source_unverified")
                if self.closed or generation!=self.generation:
                    return Result("authorization_changed")
                self.automatic_program=p
                self.active_generation=generation
                result=await self.supervised.actuator.apply(
                    Decision(p.target,p.reason,True),expected_before=p.before,
                    require_thermal=p.requires_thermal)
                if result.status in ("acknowledged","already_set"):
                    if not self.closed and generation==self.generation:
                        self.automatic_baseline=p.target
                else:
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
