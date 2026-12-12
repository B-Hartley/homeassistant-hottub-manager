"""Conservative evidence gate for automatic planning adjustments.

Source heartbeat must be explicitly verified by the administrator. HA's
last_reported alone does not demonstrate device freshness.
"""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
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
    people_at: float|None=None
    lid_at: float|None=None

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
    people,p_source=activity_source(states,bindings,atomic_bindings,"people",now)
    lid,l_source=activity_source(states,bindings,atomic_bindings,"lid",now)
    def stamp(source):
        # Age is calculated from the actual source timestamp, never HA report time.
        return round(now.timestamp()-source["age_seconds"],6) if source["status"]=="fresh" else None
    return Evidence(normalize_binary(people),normalize_lid(lid),jets,stamp(p_source),stamp(l_source))

class AutomaticEvidence:
    """Require advancing source samples as well as elapsed observer time.

    A still-fresh retained frame may be read repeatedly but is not new
    evidence. Keep per-source high-water marks even after a blocked poll or
    a booking change, so a replay cannot restart a qualifying streak.
    """
    def __init__(self):
        self.identity=None
        self.last=None
        self.occupied_since=None
        self.finished_since=None
        self.used=False
        self.samples=[None,None]
        self.occupied_samples=None
        self.finished_samples=None

    def _reset(self,forget_use=False):
        self.occupied_since=self.finished_since=None
        self.occupied_samples=self.finished_samples=None
        if forget_use:
            self.used=False

    def _observe_sources(self,t,evidence):
        stamps=(evidence.people_at,evidence.lid_at)
        values=(evidence.people,evidence.lid)
        valid=True
        discontinuity=False
        for i,(stamp,value) in enumerate(zip(stamps,values)):
            if value is None or type(stamp) not in (int,float) or not isfinite(stamp) or not 0<=t-stamp<=90:
                valid=False
                continue
            previous=self.samples[i]
            if previous is not None:
                old_at,old_value=previous
                if stamp<old_at or (stamp==old_at and value!=old_value):
                    valid=False
                    discontinuity=True
                    continue
                if stamp-old_at>90:
                    discontinuity=True
            self.samples[i]=(stamp,value)
        if discontinuity:
            self._reset(forget_use=True)
        return stamps if valid else None

    @staticmethod
    def _coverage(stamps,anchors):
        return min(stamp-anchor for stamp,anchor in zip(stamps,anchors))

    def update(self,now,booking,evidence,blocked=False):
        t=now.timestamp()
        ident=booking.id if booking else None
        if ident!=self.identity or self.last is None or not 0<t-self.last<=90 or blocked:
            self._reset(forget_use=True)
        self.identity=ident
        self.last=t
        stamps=self._observe_sources(t,evidence)
        if booking is None or blocked or not booking.start<=t<booking.end:
            return None
        if stamps is None:
            self._reset()
            return None
        # A sample predating the booking cannot contribute pre-booking time.
        anchors=tuple(max(stamp,booking.start) for stamp in stamps)
        if evidence.occupied:
            if self.occupied_since is None:
                self.occupied_since=t
                self.occupied_samples=anchors
            self.finished_since=self.finished_samples=None
            if t-self.occupied_since>=60 and self._coverage(stamps,self.occupied_samples)>=60:
                self.used=True
                if booking.end-t<=90:
                    return "auto_extend"
        elif evidence.finished and self.used:
            self.occupied_since=self.occupied_samples=None
            if self.finished_since is None:
                self.finished_since=t
                self.finished_samples=anchors
            if t-self.finished_since>=180 and self._coverage(stamps,self.finished_samples)>=180:
                return "auto_finish"
        else:
            self._reset()
        return None
