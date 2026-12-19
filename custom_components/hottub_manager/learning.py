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
    cohort: str = "normal"
    power_kw: float | None = None

def estimate(episodes, profile="closed"):
    """Return provisional loss and gain, separately; no extrapolation across profiles."""
    valid=[e for e in episodes if e.profile==profile and e.cohort=="normal" and type(e.heating) is bool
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

def recovery_summary(episodes, loss, profile="closed"):
    """Independent cold-start evidence, conditional on ordinary cooling loss."""
    from math import exp, expm1
    gains, powers = [], []
    for e in episodes:
        if (e.cohort not in ("cold_recovery", "refill") or e.profile != profile
                or e.heating is not True or not all(isfinite(x) for x in
                (e.start_c,e.end_c,e.ambient_c,e.hours))
                or not .25 <= e.hours <= 12 or e.end_c-e.start_c < .5):
            continue
        if type(e.power_kw) in (int,float) and isfinite(e.power_kw) and 0 < e.power_kw <= 30:
            powers.append(e.power_kw)
        if loss is not None and .0001 <= loss <= .2:
            coast=e.ambient_c+(e.start_c-e.ambient_c)*exp(-loss*e.hours)
            gain=(e.end_c-coast)*loss/-expm1(-loss*e.hours)
            if .1<=gain<=10:
                gains.append(gain)
    return {"recovery_gain":median(gains) if len(gains)>=3 else None,
            "recovery_heating_count":len(gains),
            "recovery_power_kw":median(powers) if powers else None,
            "heating_power_kw":median(p) if (p := [
                e.power_kw for e in episodes if e.cohort=="normal" and e.heating is True
                and e.profile==profile and type(e.power_kw) in (int,float)
                and isfinite(e.power_kw) and 0<e.power_kw<=30]) else None}

def planning_gain(model):
    """A provisional 15% slow-heating allowance; not a confidence interval."""
    gain=model.get("gain")
    if type(gain) not in (int,float) or not isfinite(gain) or gain<=0:
        return None
    recovery=model.get("recovery_gain")
    conservative=gain*.85
    if type(recovery) in (int,float) and isfinite(recovery) and recovery>0:
        conservative=min(conservative,recovery)
    return conservative

def planning_net_rate(configured, model, ambient, target):
    """Never increase the configured native deadline rate using learned data."""
    gain=planning_gain(model)
    loss=model.get("loss")
    if gain is None or not all(type(v) in (int,float) and isfinite(v)
                              for v in (loss,ambient,target)):
        return configured
    return min(configured,max(.1,gain-loss*max(0,target-ambient)))


def diagnostics(episodes, profile="closed"):
    """Explain rejection without changing the qualification policy."""
    from collections import Counter
    counts=Counter()
    profiles=Counter()
    for e in episodes:
        profiles[e.profile]+=1
        if e.cohort!="normal":
            counts["separate_recovery_cohort"]+=1
        elif e.profile!=profile:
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
