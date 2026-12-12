"""Read-only natural switching candidates across unmeasured idle water.

Heater state and target can remain observable while water is not measured.
Keep the transition's observed interval and the lag to a qualified numeric
sample. These are NOT exact thermostat thresholds and never feed readiness,
forecast hysteresis, or a physical command.
"""
from dataclasses import dataclass,asdict
from math import isfinite
from statistics import median

STABLE_SECONDS=300
MAX_GAP=90
MAX_SAMPLE_LAG=60
MAX_TRANSITION_SPAN=90
MAX_ROWS=100

def number(v,lo,hi):
    return type(v) in (int,float) and isfinite(v) and lo<=v<=hi

@dataclass(frozen=True)
class Packet:
    received: float
    sequence: int
    target: float
    heating: bool
    water: float|None

@dataclass(frozen=True)
class Candidate:
    offset: float
    interval_seconds: float
    sample_lag_seconds: float

def valid(p):
    return (isinstance(p,Packet) and number(p.received,0,1e15)
            and type(p.sequence) is int and p.sequence>=1
            and number(p.target,28,40) and abs(p.target*2-round(p.target*2))<1e-6
            and type(p.heating) is bool
            and (p.water is None or number(p.water,20,42)))

class SwitchingCandidates:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last=None
        self.stable_since=None
        self.pending=None

    def push(self,p):
        if not valid(p):
            self.reset()
            return None
        prior=self.last
        if prior is not None:
            if p.received==prior.received and p.sequence==prior.sequence:
                if p!=prior:
                    self.reset()
                return None
            if (not 0<p.received-prior.received<=MAX_GAP
                    or p.sequence<=prior.sequence or p.target!=prior.target
                    or (p.water is not None and prior.water is not None
                        and abs(p.water-prior.water)>.5)):
                self.reset()
                prior=None
        if prior is None:
            self.stable_since=p.received
        elif p.heating!=prior.heating:
            # A command-associated target change already broke continuity.
            # Require the preceding heater state and target to have been
            # continuously observed for at least five minutes.
            self.pending=None
            if (prior.received-self.stable_since>=STABLE_SECONDS
                    and p.received-prior.received<=MAX_TRANSITION_SPAN):
                self.pending=(p.heating,prior.received,p.received,p.target)
            self.stable_since=p.received
        self.last=p
        if self.pending is None:
            return None
        heating,earliest,latest,target=self.pending
        lag=p.received-latest
        if (lag>MAX_SAMPLE_LAG or p.received-earliest>MAX_TRANSITION_SPAN
                or p.heating!=heating or p.target!=target):
            self.pending=None
            return None
        if p.water is None:
            return None
        self.pending=None
        offset=target-p.water
        if not number(offset,-1,2):
            return None
        return heating,Candidate(offset,latest-earliest,lag)

def decode_rows(raw):
    result={"starts":[],"stops":[]}
    if not isinstance(raw,dict):
        return result
    for key in result:
        rows=raw.get(key)
        if not isinstance(rows,list):
            continue
        for row in rows[-MAX_ROWS:]:
            if not isinstance(row,dict) or set(row)!={"offset","interval_seconds","sample_lag_seconds"}:
                continue
            offset,interval,lag=(row[k] for k in ("offset","interval_seconds","sample_lag_seconds"))
            if (number(offset,-1,2) and number(interval,0,MAX_TRANSITION_SPAN)
                    and interval>0 and number(lag,0,MAX_SAMPLE_LAG)
                    and interval+lag<=MAX_TRANSITION_SPAN):
                result[key].append(Candidate(offset,interval,lag))
    return result

def export_rows(rows):
    return {key:[asdict(row) for row in values[-MAX_ROWS:]] for key,values in rows.items()}

def summary(rows):
    result={}
    for key,label in (("starts","start"),("stops","stop")):
        values=rows[key]
        prefix="switch_candidate_"+label
        result[prefix+"_count"]=len(values)
        result[prefix+"_offset"]=median(v.offset for v in values) if values else None
        result[prefix+"_lag"]=median(v.sample_lag_seconds for v in values) if values else None
        result[prefix+"_span"]=max(v.interval_seconds+v.sample_lag_seconds for v in values) if values else None
    return result
