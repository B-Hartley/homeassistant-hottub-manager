"""Unregistered single-command commissioning harness.

The caller must supply fresh independent safety evidence and an authenticated
administrator identity. No HA service, timer, or automatic control is wired.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from secrets import token_urlsafe,compare_digest
from .actuator import Actuator,Result,valid,probe_idle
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
    measurement_probe: bool=False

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
        if (p is None or self.clock()>=p.expires or decision.target!=p.target
                or decision.reason!=("measurement_probe" if p.measurement_probe else "supervised_test")):
            return False
        reader=self.local_evidence if p.locally_witnessed else self.evidence
        e=await reader(p.actor) if reader is not None else None
        return isinstance(e,Evidence) and e.clear and self.clock()<p.expires

    async def prepare(self,actor,target,*,locally_witnessed=False,measurement_probe=False):
        async with self.lock:
            self.permit=None
            if not isinstance(actor,str) or not actor or type(target) not in (int,float) or not isfinite(target):
                raise ValueError("Explicit actor and target required")
            if self.actuator.faulted or await self.journal.pending():
                raise ValueError("Unresolved physical operation")
            if (type(locally_witnessed) is not bool or type(measurement_probe) is not bool
                    or (measurement_probe and not locally_witnessed)):
                raise ValueError("Invalid supervision mode")
            reader=self.local_evidence if locally_witnessed else self.evidence
            e=await reader(actor) if reader is not None else None
            if not isinstance(e,Evidence):
                raise ValueError("Safety evidence unavailable: control source or authorization changed")
            if not e.clear:
                failed=[name.replace('_',' ') for name in ("administrator","writers_suspended","grid_clear",
                        "unoccupied","lid_closed","physical_agreement") if getattr(e,name) is not True]
                raise ValueError("Safety evidence incomplete: "+", ".join(failed))
            r=await asyncio.wait_for(self.transport.read(),15)
            if measurement_probe:
                if not probe_idle(r) or target!=r.target:
                    raise ValueError("Probe requires the existing setpoint and verified idle spa")
            else:
                candidate=downward_candidate(r)
                if candidate is None or abs(target-candidate)>1e-6:
                    raise ValueError("Test requires a half-degree downward adjustment")
            self.permit=Permit(token_urlsafe(24),actor,r.target,target,self.clock()+60,
                               locally_witnessed,measurement_probe)
            return self.permit

    async def execute(self,actor,token,*,locally_witnessed=False,measurement_probe=False):
        async with self.lock:
            p=self.permit
            if p is None or not isinstance(token,str) or not token.isascii() or actor!=p.actor or not compare_digest(token,p.token):
                return Result("invalid_permit")
            self.permit=None
            if (type(locally_witnessed) is not bool or locally_witnessed!=p.locally_witnessed
                    or type(measurement_probe) is not bool or measurement_probe!=p.measurement_probe):
                return Result("invalid_permit")
            if self.clock()>=p.expires:
                return Result("expired_permit")
            self.executing=p
            try:
                if p.measurement_probe:
                    return await self.actuator.apply(Decision(p.target,"measurement_probe",True),
                        expected_before=p.before,require_native=True,reassert=True)
                return await self.actuator.apply(Decision(p.target,"supervised_test",True),expected_before=p.before)
            finally:
                self.executing=None

    async def cancel(self):
        async with self.lock:
            self.permit=None
