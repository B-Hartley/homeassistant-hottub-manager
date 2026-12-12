"""Conservative evidence gate for automatic planning adjustments.

Source heartbeat must be explicitly verified by the administrator. HA's
last_reported alone does not demonstrate device freshness.
"""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from .activity_inputs import normalize_binary,normalize_lid,combine_jets
from .frame_evidence import read_packet_sample

def source_sample(states,entity,now,max_age=90):
    """Return value, reason, age and the exact source-provided epoch time."""
    if not entity:
        return None,"not_configured",None,None
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return None,"unavailable",None,None
    stamp=state.attributes.get("source_updated_at")
    if stamp is None:
        return None,"missing_source_timestamp",None,None
    try:
        if isinstance(stamp,str):
            stamp=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if (not isinstance(stamp,datetime) or stamp.tzinfo is None or stamp.utcoffset() is None
                or not isinstance(now,datetime) or now.tzinfo is None or now.utcoffset() is None):
            return None,"invalid_source_timestamp",None,None
        # Wall-clock subtraction with the same ZoneInfo ignores a DST fold.
        # Freshness and automatic dwell use absolute source instants.
        source_at=stamp.timestamp()
        age=now.timestamp()-source_at
        if age<0:
            return None,"future_source_timestamp",age,None
        if age>max_age:
            return None,"stale_source_timestamp",age,None
        return state.state,"fresh",age,source_at
    except (TypeError,ValueError,OverflowError):
        return None,"invalid_source_timestamp",None,None

def source_evidence(states,entity,now,max_age=90):
    return source_sample(states,entity,now,max_age)[:3]

def fresh_value(states,entity,now,max_age=90):
    return source_evidence(states,entity,now,max_age)[0]

@dataclass(frozen=True)
class SourceSample:
    identity: tuple[str,...]
    timestamp: float
    value: bool|str

@dataclass(frozen=True)
class Evidence:
    people: bool|None
    lid: str|None
    jets: bool|None
    people_sample: SourceSample|None=None
    lid_sample: SourceSample|None=None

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
        value,reason,age,stamp=read_packet_sample(states,entity,role,bindings.get(role),now)
        return value,{"entity":entity,"status":reason,"age_seconds":age,
                      "method":"atomic_frame","source_timestamp":stamp}
    entity=bindings.get(role)
    value,reason,age,stamp=source_sample(states,entity,now)
    return value,{"entity":entity,"status":reason,"age_seconds":age,
                  "method":"source_timestamp","source_timestamp":stamp}

def read_evidence(states,bindings,now,*,physical_pumps=None,atomic_bindings=None):
    jets=(packet_jets(physical_pumps) if physical_pumps is not None else
          combine_jets(normalize_binary(fresh_value(states,bindings.get(key),now))
                       for key in ("jets","jets_second") if bindings.get(key)))
    def sample(role,normalize):
        raw,details=activity_source(states,bindings,atomic_bindings,role,now)
        value=normalize(raw)
        if value is None or details["status"]!="fresh":
            return value,None
        identity=(role,details["method"],details["entity"],bindings.get(role))
        return value,SourceSample(identity,details["source_timestamp"],value)
    people,people_sample=sample("people",normalize_binary)
    lid,lid_sample=sample("lid",normalize_lid)
    return Evidence(people,lid,jets,people_sample,lid_sample)

class AutomaticEvidence:
    def __init__(self):
        self.identity=None
        self.last=None
        self.occupied_since=None
        self.finished_since=None
        self.used=False
        self.samples=None
        self.occupied_samples=None
        self.finished_samples=None

    def _reset(self,*,usage=False):
        self.occupied_since=self.finished_since=None
        self.occupied_samples=self.finished_samples=None
        if usage:
            self.used=False

    def _source_progress(self,evidence,t):
        """Retain duplicate observations, but never turn polling into source time."""
        if type(evidence.people) is not bool or evidence.lid not in ("closed","open","half_open"):
            self._reset()
            return None
        samples=(evidence.people_sample,evidence.lid_sample)
        for sample,value in zip(samples,(evidence.people,evidence.lid)):
            if (not isinstance(sample,SourceSample) or type(sample.identity) is not tuple or not sample.identity
                    or not all(isinstance(part,str) and part for part in sample.identity)
                    or type(sample.timestamp) not in (int,float) or not isfinite(sample.timestamp)
                    or not 0<=t-sample.timestamp<=90 or type(sample.value) is not type(value)
                    or sample.value!=value):
                # A short classification uncertainty breaks the current
                # dwell, not the fact that this booking was already used.
                # Retained watermarks check continuity when data recovers.
                self._reset()
                return None
        if self.samples is not None:
            unchanged=tuple((new,old) for new,old in zip(samples,self.samples)
                            if new.identity==old.identity)
            if any(new.timestamp<old.timestamp or
                     (new.timestamp==old.timestamp and new.value!=old.value)
                     for new,old in unchanged):
                # Keep the previous watermarks. Replayed/regressed samples may
                # not establish a new dwell on the next identical HA poll,
                # including when the other source was rebound concurrently.
                self._reset(usage=True)
                return None
            if (any(new.identity!=old.identity for new,old in zip(samples,self.samples))
                    or any(new.timestamp-old.timestamp>90 for new,old in unchanged)):
                self._reset(usage=True)
        self.samples=samples
        return tuple(sample.timestamp for sample in samples)

    @staticmethod
    def _elapsed(t,since,samples,start,duration):
        return t-since>=duration and all(new-old>=duration for new,old in zip(samples,start))

    def update(self,now,booking,evidence,blocked=False):
        t=now.timestamp()
        ident=booking.id if booking else None
        if ident!=self.identity or self.last is None or not 0<t-self.last<=90 or blocked:
            self._reset(usage=True)
        self.identity=ident
        self.last=t
        if booking is None or blocked or not booking.start<=t<booking.end:
            return None
        samples=self._source_progress(evidence,t)
        if samples is None:
            return None
        if evidence.occupied:
            if self.occupied_since is None:
                self.occupied_since=t
                self.occupied_samples=samples
            self.finished_since=None
            self.finished_samples=None
            if self._elapsed(t,self.occupied_since,samples,self.occupied_samples,60):
                self.used=True
                if booking.end-t<=90: return "auto_extend"
        elif evidence.finished and self.used:
            self.occupied_since=None
            self.occupied_samples=None
            if self.finished_since is None:
                self.finished_since=t
                self.finished_samples=samples
            if self._elapsed(t,self.finished_since,samples,self.finished_samples,180): return "auto_finish"
        else:
            self._reset()
        return None
