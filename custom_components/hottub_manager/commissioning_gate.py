"""Persistent commissioning evidence, with deliberately volatile write permission.

No service registration and no device I/O. A restart always disarms.
The caller must provide authenticated, current independent evidence.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Evidence:
    administrator: bool
    writers_suspended: bool
    readiness_reviewed: bool
    supervised_test_passed: bool
    physical_agreement: bool
    source_identity: str

    def permits(self,source):
        return bool(source) and self.source_identity==source and all(
            flag is True for flag in (self.administrator,self.writers_suspended,
            self.readiness_reviewed,self.supervised_test_passed,self.physical_agreement))

class CommissioningGate:
    def __init__(self,store,source_identity,clock,evidence):
        self.store=store
        self.source=source_identity
        self.clock=clock
        self.evidence=evidence
        self.lock=asyncio.Lock()
        self.actor=None
        self.generation=0

    def disarm(self):
        # Synchronous revocation also invalidates in-flight authorization checks.
        self.generation+=1
        self.actor=None

    async def arm(self,actor):
        async with self.lock:
            self.disarm()
            generation=self.generation
            if not isinstance(actor,str) or not actor.strip():
                return False
            try:
                current=await self.evidence(actor)
                if not isinstance(current,Evidence) or not current.permits(self.source):
                    return False
                timestamp=self.clock()
                if not isfinite(timestamp):
                    return False
                await self.store.async_save({"source_identity":self.source,
                    "reviewed_by":actor,"reviewed_at":timestamp,
                    "outcome":"commissioning_reviewed"})
                current=await self.evidence(actor)
                if (generation!=self.generation or not isinstance(current,Evidence)
                        or not current.permits(self.source)):
                    return False
                self.actor=actor
                return True
            except asyncio.CancelledError:
                self.disarm()
                raise
            except Exception:
                self.disarm()
                return False

    async def permits(self,*,retain_on_failure=False):
        """A failed sample never permits a write. Standby callers may evaluate
        a strictly no-command pause before explicitly disarming the gate.
        All command-boundary callers retain the default fail-closed behavior.
        """
        async with self.lock:
            actor=self.actor
            generation=self.generation
            if actor is None:
                return False
            try:
                current=await self.evidence(actor)
                if (generation==self.generation and isinstance(current,Evidence)
                        and current.permits(self.source)):
                    return True
            except asyncio.CancelledError:
                self.disarm()
                raise
            except Exception:
                pass
            if not retain_on_failure or generation!=self.generation:
                self.disarm()
            return False
