"""Recorder-only thermal segments anchored to actual observations.

State persistence is an explicit bounded historical assumption, not live
communication evidence. Never interpolate across unknown states or mode changes.
"""
from collections import Counter
from math import isfinite
from .learning import Episode

def segments(changes,start,end):
    if not all(isfinite(v) for v in (start,end)) or not 0<end-start<=14*86400:
        raise ValueError("Invalid historical interval")
    events=sorted(changes,key=lambda c:c.timestamp)
    latest={}
    anchor=None
    episodes=[]
    counts=Counter()
    quarantine_until=start
    i=0
    recent_water=[]
    # Integrate actual ambient observations over each candidate interval.
    ambient_area=0.
    last_time=None
    ambient_min=ambient_max=None
    while i<len(events):
        t=events[i].timestamp
        batch={}
        while i<len(events) and events[i].timestamp==t:
            c=events[i]; batch[c.field]=c.value; i+=1
        if t>end: break
        # Check age before applying refreshed values: an update cannot
        # retroactively certify a previously expired source interval.
        if anchor is not None and any(t-latest[k][0]>limit for k,limit in
                (("water",10800),("heating",10800),("ambient",10800),("profile",86400))):
            anchor=None; counts["expired_before_refresh"]+=1
        if last_time is not None and anchor is not None:
            ambient=latest.get("ambient")
            if ambient is None or t-last_time>10800 or t-ambient[0]>10800:
                anchor=None; counts["ambient_or_observation_gap"]+=1
            else:
                ambient_area+=ambient[1]*(t-last_time)
        for k,v in batch.items(): latest[k]=(t,v)
        last_time=t
        vals={k:v[1] for k,v in latest.items()}
        valid=(all(type(vals.get(k)) in (int,float) and isfinite(vals[k]) for k in ("water","ambient"))
               and type(vals.get("heating")) is bool and vals.get("profile")=="closed"
               and t-latest["ambient"][0]<=10800 and t-latest["profile"][0]<=86400
               and t-latest["heating"][0]<=10800 and t-latest["water"][0]<=10800)
        if not valid or t<start:
            recent_water=[]
            if anchor is not None: counts["invalid_or_expired_state"]+=1
            anchor=None
            continue
        water=vals["water"]; ambient=vals["ambient"]; heating=vals["heating"]
        if "water" in batch:
            recent_water=[(ts,v) for ts,v in recent_water if 0<t-ts<=300]
            if any(abs(water-v)>=1 for ts,v in recent_water):
                quarantine_until=t+1800
                anchor=None; counts["abrupt_change"]+=1
                recent_water=[]
            recent_water.append((t,water))
        if t<quarantine_until:
            anchor=None
            continue
        if anchor is not None:
            ambient_min=min(ambient_min,ambient); ambient_max=max(ambient_max,ambient)
            if heating!=anchor[2] or ambient_max-ambient_min>1 or t-anchor[0]>10800:
                anchor=None; counts["changed_conditions_or_span"]+=1
        if water<28 or water>42:
            anchor=None; continue
        if "water" not in batch: continue
        if anchor is not None:
            duration=t-anchor[0]
            delta=water-anchor[1]
            # A half-degree change can be meaningful over a longer
            # cooling period. Keep a full degree for short intervals.
            if duration>=900 and (abs(delta)>=1 or
                    (not heating and duration>=5400 and delta<=-.5)):
                # Reject rapid changes inconsistent with normal closed-cover dynamics.
                rate=delta/(duration/3600)
                if (heating and 0<rate<=5) or (not heating and -1.5<=rate<0):
                    episodes.append(Episode(anchor[1],water,ambient_area/duration,duration/3600,heating,"closed"))
                else:
                    counts["unexpected_temperature_rate"]+=1
                    quarantine_until=t+1800
                anchor=None
        if anchor is None and t>=quarantine_until:
            anchor=(t,water,heating)
            ambient_area=0.
            ambient_min=ambient_max=ambient
    return episodes,dict(counts)
