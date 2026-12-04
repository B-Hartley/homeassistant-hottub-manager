"""Robust preliminary thermal estimates from independent stable episodes."""
from dataclasses import dataclass
from math import isfinite, log
from statistics import median

@dataclass(frozen=True)
class Episode:
    start_c: float
    end_c: float
    ambient_c: float
    hours: float
    heating: bool
    profile: str

def estimate(episodes, profile="closed"):
    """Return provisional loss and gain, separately; no extrapolation across profiles."""
    valid=[e for e in episodes if e.profile==profile and type(e.heating) is bool
           and all(isfinite(x) for x in (e.start_c,e.end_c,e.ambient_c,e.hours))
           and .25<=e.hours<=12 and min(e.start_c,e.end_c)-e.ambient_c>=5]
    losses=[]
    for e in valid:
        if not e.heating and e.start_c-e.end_c>=.5:
            k=log((e.start_c-e.ambient_c)/(e.end_c-e.ambient_c))/e.hours
            if .0001<=k<=.2: losses.append(k)
    k=median(losses) if len(losses)>=3 else None
    gains=[]
    if k is not None:
        from math import exp, expm1
        for e in valid:
            if e.heating and e.end_c-e.start_c>=.5:
                coast=e.ambient_c+(e.start_c-e.ambient_c)*exp(-k*e.hours)
                h=(e.end_c-coast)*k/-expm1(-k*e.hours)
                if .1<=h<=10: gains.append(h)
    return {"loss":k,"gain":median(gains) if len(gains)>=3 else None,
            "cooling_count":len(losses),"heating_count":len(gains)}
