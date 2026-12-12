"""Independent authority for one bounded reduction of same-runtime demand.

Neither stored command history nor a target program supplies this authority.
The installed HA owner does not provide this evidence or enable this path.
"""
from dataclasses import dataclass
from math import isfinite

RELEASE_SECONDS=15

@dataclass(frozen=True)
class ReleaseEvidence:
    administrator: bool
    writers_suspended: bool
    configuration_current: bool
    source_identity: str

    def permits(self,source):
        return (isinstance(source,str) and bool(source)
                and self.source_identity==source
                and all(flag is True for flag in
                        (self.administrator,self.writers_suspended,self.configuration_current)))

@dataclass(frozen=True)
class ReleaseClaim:
    actor: str
    operation: str
    before: float
    source: str
    entity: str
    generation: int
    started: float
    deadline: float

    def usable(self,now):
        return (all(isinstance(value,str) and bool(value.strip()) for value in
                    (self.actor,self.operation,self.source,self.entity))
                and type(self.generation) is int and self.generation>=0
                and all(type(value) in (int,float) and isfinite(value) for value in
                        (self.before,self.started,self.deadline,now))
                and 28<self.before<=40 and self.before*2==round(self.before*2)
                and self.started>=0 and 0<self.deadline-self.started<=RELEASE_SECONDS
                and self.started<=now<self.deadline)
