"""Pure experimental thermostat simulator; never sends commands."""
from dataclasses import dataclass
from math import isfinite,ceil

@dataclass(frozen=True)
class Hysteresis:
    start_delta: float=1.0
    stop_delta: float=-.5
    increment: float=.5
    def __post_init__(self):
        if not all(isfinite(x) for x in (self.start_delta,self.stop_delta,self.increment)) or not -1<=self.stop_delta<self.start_delta<=2 or self.start_delta<=0 or self.increment!=.5:
            raise ValueError("Invalid hypothetical hysteresis")
    def demand(self,water,target,heating):
        if not all(isfinite(x) for x in (water,target)) or type(heating) is not bool or not 28<=target<=40 or abs(target*2-round(target*2))>1e-8:
            raise ValueError("Invalid thermostat observation")
        return water<target-self.stop_delta if heating else water<=target-self.start_delta

def simulate(model,water,ambient,target,heating,minutes,band=Hysteresis()):
    """One-minute maximum integration steps; no assumed minimum cycle times.
    Returns end temperature, heater state and estimated heating minutes.
    """
    if not isfinite(minutes) or not 0<=minutes<=60:
        raise ValueError("Invalid simulation duration")
    remaining=minutes
    used=0.
    while remaining>1e-9:
        step=min(1.,remaining)
        heating=band.demand(water,target,heating)
        water=model.temperature(water,ambient,step/60,int(heating))
        if heating: used+=step
        remaining-=step
    return water,heating,used

def candidates(model,water,ambient,heating,minutes,desired_minutes,desired_end,band=Hysteresis()):
    """Rank hypothetical half-degree targets by duty and temperature errors.
    Reject paths outside the temperature bounds, including intermediate steps.
    Not a calibrated controller or a guarantee of actual device response.
    """
    if not all(isfinite(x) for x in (water,ambient,minutes,desired_minutes,desired_end)) or not 28<=water<=40 or not 28<=desired_end<=40 or not 0<=desired_minutes<=minutes<=60 or type(heating) is not bool:
        raise ValueError("Invalid candidate inputs")
    rows=[]
    for i in range(56,81):
        target=i/2
        t=water
        on=heating
        used=0.
        remaining=minutes
        valid=True
        while remaining>1e-9:
            step=min(1.,remaining)
            t,on,h=simulate(model,t,ambient,target,on,step,band)
            used+=h
            remaining-=step
            if not 28<=t<=40:
                valid=False
                break
        if valid:
            rows.append((target,t,used))
    return sorted(rows,key=lambda r:(abs(r[2]-desired_minutes),abs(r[1]-desired_end),r[0]))
