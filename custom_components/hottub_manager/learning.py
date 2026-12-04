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

def diagnostics(episodes, profile="closed"):
    """Explain rejection without changing the qualification policy."""
    from collections import Counter
    counts=Counter()
    profiles=Counter()
    for e in episodes:
        profiles[e.profile]+=1
        if e.profile!=profile:
            counts["different_profile"]+=1
        elif type(e.heating) is not bool or not all(isfinite(x) for x in (e.start_c,e.end_c,e.ambient_c,e.hours)):
            counts["invalid_sample"]+=1
        elif not .25<=e.hours<=12:
            counts["duration"]+=1
        elif min(e.start_c,e.end_c)-e.ambient_c<5:
            counts["ambient_gap"]+=1
        elif e.heating:
            counts["heating_candidate" if e.end_c-e.start_c>=.5 else "heating_change_too_small_or_wrong_direction"]+=1
        elif e.start_c-e.end_c<.5:
            counts["cooling_change_too_small_or_wrong_direction"]+=1
        else:
            k=log((e.start_c-e.ambient_c)/(e.end_c-e.ambient_c))/e.hours
            counts["cooling_candidate" if .0001<=k<=.2 else "cooling_coefficient_out_of_range"]+=1
    return {"episode_profiles":dict(sorted(profiles.items())),
            "episode_classification":dict(sorted(counts.items())),
            "heating_candidates_before_loss_fit":counts["heating_candidate"]}
