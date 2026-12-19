"""Pure historical replay adapter for normalized, timestamped source changes.

Recorder retrieval and source-specific freshness policies belong to the caller.
Never forward-fill through an explicitly unknown state.
"""
from dataclasses import dataclass
from math import isfinite
from .episode_collection import Collector, Sample

FIELDS={"water","ambient","heating","profile"}

@dataclass(frozen=True)
class Change:
    timestamp: float
    field: str
    value: object

def exclude_water_changes(changes, intervals, start, end):
    """Clear all carried values at drain start; only new readings after finish qualify."""
    result=list(changes)
    for a,b in intervals:
        b=end if b is None else b
        if b<start or a>end:
            continue
        a=max(a,start)
        # Require new source changes after the completion marker.
        result=[c for c in result if not a<=c.timestamp<=b]
        result.extend(Change(a,field,None) for field in FIELDS)
    return sorted(result,key=lambda c:c.timestamp)

def replay(changes, start, end, max_age):
    """Replay an aligned historical interval on a 30-second grid.

    max_age is a per-source validity duration in seconds, explicitly supplied
    by the adapter. Equal-time updates are applied together before sampling.
    """
    if not all(isfinite(x) for x in (start,end)) or not 0<end-start<=14*86400:
        raise ValueError("Invalid replay interval")
    if set(max_age)!=FIELDS or not all(isfinite(v) and 0<v<=86400 for v in max_age.values()):
        raise ValueError("Invalid source validity windows")
    events=sorted(changes,key=lambda c:c.timestamp)
    if any(c.field not in FIELDS or not isfinite(c.timestamp) for c in events):
        raise ValueError("Invalid change")
    latest={}
    collector=Collector()
    episodes=[]
    index=0
    t=start
    while t<=end:
        while index<len(events) and events[index].timestamp<=t:
            c=events[index]
            # An explicit unknown may begin and end between replay ticks.
            # Break the collector even when a later event restores the value
            # before the next 30-second sample. Retain disturbance quarantine.
            if c.value is None:
                collector.push(None)
            latest[c.field]=c
            index+=1
        values={k:c.value for k,c in latest.items() if t-c.timestamp<=max_age[k]}
        sample=None
        if set(values)==FIELDS and all(type(values[k]) in (int,float) for k in ("water","ambient")):
            if 28<=values["water"]<=42:
                sample=Sample(t,values["water"],values["ambient"],values["heating"],values["profile"])
        episode=collector.push(sample)
        if episode is not None:
            episodes.append(episode)
        t+=30
    return episodes
