"""Bounded, anonymous local usage summaries; no camera data."""
from dataclasses import dataclass
from math import isfinite
from statistics import median
from datetime import datetime
from zoneinfo import ZoneInfo

PROFILES={"auto","half_open_no_jets","open_no_jets","open_with_jets"}

@dataclass(frozen=True)
class Usage:
    start: float
    end: float
    profile: str
    booked: bool
    confidence: str="confirmed"

    def __post_init__(self):
        if not all(type(v) in (int,float) and isfinite(v) for v in (self.start,self.end)):
            raise ValueError("Invalid timestamps")
        if not 60<=self.end-self.start<=86400 or self.profile not in PROFILES or type(self.booked) is not bool or self.confidence not in ("confirmed","inferred"):
            raise ValueError("Invalid usage record")

def summarize(records,now,zone,days=30):
    selected=[r for r in records if now-days*86400<=r.end<=now]
    profiles={}
    slots={}
    tz=ZoneInfo(zone)
    for r in selected:
        minutes=(r.end-r.start)/60
        profiles.setdefault(r.profile,[]).append(minutes)
        local=datetime.fromtimestamp(r.start,tz)
        key=f"{local.weekday()}:{'am' if local.hour<12 else 'pm'}"
        slots.setdefault(key,[]).append(minutes)
    def groups(values):
        return {k:{"count":len(v),"median_minutes":round(median(v),1)} for k,v in values.items()}
    return {"count":len(selected),"minutes":round(sum((r.end-r.start)/60 for r in selected),1),
            "booked_count":sum(r.booked for r in selected),
            "inferred_count":sum(r.confidence=="inferred" for r in selected),"profiles":groups(profiles),"slots":groups(slots)}
