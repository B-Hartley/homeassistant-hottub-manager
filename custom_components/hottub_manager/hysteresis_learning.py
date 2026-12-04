"""Bounded historical transition evidence; estimates are diagnostic only."""
from dataclasses import dataclass
from math import isfinite
from statistics import median

@dataclass(frozen=True)
class Observation:
    timestamp: float
    water: float
    target: float
    heating: bool

def valid(o):
    return isinstance(o,Observation) and all(type(x) in (int,float) and isfinite(x) for x in (o.timestamp,o.water,o.target)) and 20<=o.water<=42 and 28<=o.target<=40 and abs(o.target*2-round(o.target*2))<1e-8 and type(o.heating) is bool

def learn(observations):
    """Require five minutes of observed stable setpoint before each transition.
    No gap above 90 seconds, no abrupt temperature change, no interpolation
    across unknown readings. Report observed offsets, not exact thresholds.
    """
    starts=[]; stops=[]; prev=None; stable_since=None
    for o in observations:
        if not valid(o):
            prev=None; stable_since=None
            continue
        if prev is None or not 0<o.timestamp-prev.timestamp<=90 or o.target!=prev.target or abs(o.water-prev.water)>0.5:
            stable_since=o.timestamp
        elif o.heating!=prev.heating:
            delta=o.target-o.water
            if o.timestamp-stable_since>=300 and -1<=delta<=2:
                (starts if o.heating else stops).append(delta)
            stable_since=o.timestamp
        prev=o
    starts=starts[-100:]; stops=stops[-100:]
    a=median(starts) if len(starts)>=3 else None
    b=median(stops) if len(stops)>=3 else None
    status="insufficient_evidence"
    if a is not None and b is not None:
        status="provisional" if a>b else "inconsistent"
    return {"hysteresis_start_count":len(starts),"hysteresis_stop_count":len(stops),
            "hysteresis_start_offset":a,"hysteresis_stop_offset":b,"hysteresis_status":status}

def from_recorder(states):
    """Do not manufacture fresh samples from sparse Recorder state changes."""
    for s in states:
        try:
            yield Observation(s.last_updated.timestamp(),float(s.attributes["current_temperature"]),
                float(s.attributes["temperature"]),{"heat":True,"off":False}[s.state])
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            yield None
