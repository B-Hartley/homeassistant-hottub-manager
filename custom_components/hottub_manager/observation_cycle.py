"""Bounded observation handoff; a pending refresh never carries a program."""
from dataclasses import dataclass
from math import isfinite
from .target_program import TargetProgram

MAX_REFRESH_SECONDS=15

def valid_time(value):
    return type(value) in (int,float) and isfinite(value) and value>=0

@dataclass(frozen=True)
class ProgramSnapshot:
    status: str
    source: str
    generation: int
    program: TargetProgram|None=None
    started: float|None=None
    deadline: float|None=None

    def may_defer(self,now,source):
        """Retaining existing ownership briefly is never command permission."""
        return (self.status=="refreshing" and self.program is None
                and isinstance(source,str) and source.startswith("climate.")
                and self.source==source and type(self.generation) is int and self.generation>0
                and valid_time(now) and valid_time(self.started) and valid_time(self.deadline)
                and 0<self.deadline-self.started<=MAX_REFRESH_SECONDS
                and self.started<=now<self.deadline)

class ObservationCycle:
    """Track one serialized refresh and reject late or retired publication."""
    def __init__(self):
        self.generation=0
        self.status="not_started"
        self.started=None
        self.deadline=None

    def begin(self,now):
        if self.status=="closed":
            raise RuntimeError("Observer closed")
        if not valid_time(now):
            self.status="failed"
            raise ValueError("Invalid observation clock")
        self.generation+=1
        self.started=now
        self.deadline=now+MAX_REFRESH_SECONDS
        self.status="refreshing"
        return self.generation

    def _in_time(self,now):
        return (valid_time(now) and valid_time(self.started) and valid_time(self.deadline)
                and self.started<=now<self.deadline)

    def complete(self,generation,now,available):
        if generation!=self.generation or self.status!="refreshing":
            return False
        if not self._in_time(now):
            self.status="refresh_timed_out"
            return False
        self.status="ready" if available else "unavailable"
        return available

    def fail(self,generation,status="failed"):
        if generation==self.generation and self.status=="refreshing":
            self.status=status

    def close(self):
        self.status="closed"

    def snapshot(self,source,now):
        if self.status=="refreshing" and not self._in_time(now):
            # Latch the expiry so a late result cannot revive this cycle.
            self.status="refresh_timed_out"
        return ProgramSnapshot(self.status,source,self.generation,
                               started=self.started,deadline=self.deadline)
