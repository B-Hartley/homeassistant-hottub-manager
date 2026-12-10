"""Conservative evidence gate for automatic planning adjustments.

Source heartbeat must be explicitly verified by the administrator. HA's
last_reported alone does not demonstrate device freshness.
"""
from dataclasses import dataclass
from datetime import datetime
from .activity_inputs import normalize_binary,normalize_lid,combine_jets
from .frame_evidence import read_packet

def source_evidence(states,entity,now,max_age=90):
    """Return value, reason and age using only a source-provided timestamp."""
    if not entity:
        return None,"not_configured",None
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return None,"unavailable",None
    stamp=state.attributes.get("source_updated_at")
    if stamp is None:
        return None,"missing_source_timestamp",None
    try:
        if isinstance(stamp,str):
            stamp=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if not isinstance(stamp,datetime) or stamp.tzinfo is None or stamp.utcoffset() is None:
            return None,"invalid_source_timestamp",None
        age=(now-stamp).total_seconds()
        if age<0:
            return None,"future_source_timestamp",age
        if age>max_age:
            return None,"stale_source_timestamp",age
        return state.state,"fresh",age
    except (TypeError,ValueError,OverflowError):
        return None,"invalid_source_timestamp",None

def fresh_value(states,entity,now,max_age=90):
    return source_evidence(states,entity,now,max_age)[0]

@dataclass(frozen=True)
class Evidence:
    people: bool|None
    lid: str|None
    jets: bool|None

    @property
    def occupied(self):
        return self.people is True and self.lid in ("open","half_open")

    @property
    def finished(self):
        return self.people is False and self.lid=="closed" and self.jets is False

def packet_jets(pumps):
    """Both physical pumps must be known off before declaring jets inactive."""
    if not isinstance(pumps,(tuple,list)) or len(pumps)!=2:
        return None
    return combine_jets(True if value in ("Low","High") else False if value=="Off" else None
                        for value in pumps)

def activity_source(states,bindings,atomic_bindings,role,now):
    entity=(atomic_bindings or {}).get(role)
    if entity:
        value,reason,age=read_packet(states,entity,role,bindings.get(role),now)
        return value,{"entity":entity,"status":reason,"age_seconds":age,"method":"atomic_frame"}
    entity=bindings.get(role)
    value,reason,age=source_evidence(states,entity,now)
    return value,{"entity":entity,"status":reason,"age_seconds":age}

def read_evidence(states,bindings,now,*,physical_pumps=None,atomic_bindings=None):
    jets=(packet_jets(physical_pumps) if physical_pumps is not None else
          combine_jets(normalize_binary(fresh_value(states,bindings.get(key),now))
                       for key in ("jets","jets_second") if bindings.get(key)))
    people,_=activity_source(states,bindings,atomic_bindings,"people",now)
    lid,_=activity_source(states,bindings,atomic_bindings,"lid",now)
    return Evidence(normalize_binary(people),normalize_lid(lid),jets)

class AutomaticEvidence:
    def __init__(self):
        self.identity=None
        self.last=None
        self.occupied_since=None
        self.finished_since=None
        self.used=False

    def update(self,now,booking,evidence,blocked=False):
        t=now.timestamp()
        ident=booking.id if booking else None
        if ident!=self.identity or self.last is None or not 0<t-self.last<=90 or blocked:
            self.occupied_since=self.finished_since=None
            self.used=False
        self.identity=ident
        self.last=t
        if booking is None or blocked or not booking.start<=t<booking.end:
            return None
        if evidence.occupied:
            if self.occupied_since is None: self.occupied_since=t
            self.finished_since=None
            if t-self.occupied_since>=60:
                self.used=True
                if booking.end-t<=90: return "auto_extend"
        elif evidence.finished and self.used:
            self.occupied_since=None
            if self.finished_since is None: self.finished_since=t
            if t-self.finished_since>=180: return "auto_finish"
        else:
            self.occupied_since=self.finished_since=None
        return None
