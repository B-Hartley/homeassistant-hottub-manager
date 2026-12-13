"""Unregistered single-command commissioning harness.

The caller must supply fresh independent safety evidence and an authenticated
administrator identity. No HA service, timer, or automatic control is wired.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from secrets import token_urlsafe,compare_digest
from .actuator import Actuator,Result,valid
from .policy import Decision

@dataclass(frozen=True)
class Evidence:
    administrator: bool
    writers_suspended: bool
    grid_clear: bool
    unoccupied: bool
    lid_closed: bool
    physical_agreement: bool

    @property
    def clear(self):
        return all(v is True for v in (self.administrator,self.writers_suspended,self.grid_clear,
                                       self.unoccupied,self.lid_closed,self.physical_agreement))

@dataclass(frozen=True)
class Permit:
    token: str
    actor: str
    before: float
    target: float
    expires: float
    locally_witnessed: bool=False

def downward_candidate(reading):
    """Describe the one permitted test setpoint; not permission to transmit."""
    if reading is None or reading.native_mode!="ready" or reading.step!=.5:
        return None
    before=reading.target
    if type(before) not in (int,float) or not isfinite(before):
        return None
    target=before-.5
    if not 28<=target<=39.5 or not valid(reading,target):
        return None
    return target

class SupervisedTest:
    def __init__(self,transport,journal,evidence,clock,*,local_evidence=None):
        self.transport=transport
        self.journal=journal
        self.evidence=evidence
        self.local_evidence=local_evidence
        self.clock=clock
        self.lock=asyncio.Lock()
        self.permit=None
        self.executing=None
        self.actuator=Actuator(transport,journal,self._authorize)

    async def _authorize(self,decision):
        p=self.executing
        if p is None or self.clock()>=p.expires or decision.target!=p.target:
            return False
        reader=self.local_evidence if p.locally_witnessed else self.evidence
        e=await reader(p.actor) if reader is not None else None
        return isinstance(e,Evidence) and e.clear and self.clock()<p.expires

    async def prepare(self,actor,target,*,locally_witnessed=False):
        async with self.lock:
            self.permit=None
            if not isinstance(actor,str) or not actor or type(target) not in (int,float) or not isfinite(target):
                raise ValueError("Explicit actor and target required")
            if self.actuator.faulted or await self.journal.pending():
                raise ValueError("Unresolved physical operation")
            if type(locally_witnessed) is not bool:
                raise ValueError("Invalid supervision mode")
            reader=self.local_evidence if locally_witnessed else self.evidence
            e=await reader(actor) if reader is not None else None
            if not isinstance(e,Evidence) or not e.clear:
                raise ValueError("Safety evidence incomplete")
            r=await asyncio.wait_for(self.transport.read(),15)
            # First test is a downward half-degree adjustment only. No heat boost.
            candidate=downward_candidate(r)
            if candidate is None or abs(target-candidate)>1e-6:
                raise ValueError("Test requires a half-degree downward adjustment")
            self.permit=Permit(token_urlsafe(24),actor,r.target,target,self.clock()+60,locally_witnessed)
            return self.permit

    async def execute(self,actor,token,*,locally_witnessed=False):
        async with self.lock:
            p=self.permit
            if p is None or not isinstance(token,str) or not token.isascii() or actor!=p.actor or not compare_digest(token,p.token):
                return Result("invalid_permit")
            self.permit=None
            if type(locally_witnessed) is not bool or locally_witnessed!=p.locally_witnessed:
                return Result("invalid_permit")
            if self.clock()>=p.expires:
                return Result("expired_permit")
            self.executing=p
            try:
                return await self.actuator.apply(Decision(p.target,"supervised_test",True),expected_before=p.before)
            finally:
                self.executing=None

    async def cancel(self):
        async with self.lock:
            self.permit=None
