"""Bounded discrete advisory planner for multiple scheduled checkpoints.

Each interval has a known ambient temperature, price and permission to heat.
Temperature buckets bound the search, but each retained trajectory preserves
its unrounded physical temperature and is checked against actual constraints.
No device commands or event enrollment are performed.
"""
from dataclasses import dataclass
from math import floor, isfinite
from .thermal import ThermalModel

@dataclass(frozen=True)
class Interval:
    hours: float
    ambient: float
    price: float
    allowed: bool=True
    required_end: float|None=None
    loss: float|None=None
    maximum_end: float|None=None

@dataclass(frozen=True)
class Plan:
    cost: float
    heating_hours: tuple
    temperatures: tuple

def optimize(model, water, intervals, *, standby=28, cap=40, step=.1):
    """Approximate minimum modeled cost among off/full-on/quarter-duty actions.
    Bucket pruning may discard useful alternatives; returned paths remain feasible.
    Heating is assumed to occur at the end of each interval.
    Returns None if constraints cannot be met, never relaxes them silently.
    """
    intervals=tuple(intervals)
    if not 1<=len(intervals)<=576 or not all(isfinite(x) for x in (water,standby,cap,step)) or not 0<=standby<=cap<=40 or not .05<=step<=1 or not standby<=water<=cap:
        raise ValueError("Invalid planning inputs")
    def bucket(t): return floor(t/step+1e-8)
    states={bucket(water):Plan(0,(),())}
    for i in intervals:
        if not all(isfinite(x) for x in (i.hours,i.ambient,i.price)) or not 0<i.hours<=1 or i.price<0 or type(i.allowed) is not bool:
            raise ValueError("Invalid interval")
        if i.required_end is not None and (not isfinite(i.required_end) or not standby<=i.required_end<=cap):
            raise ValueError("Invalid checkpoint")
        if i.maximum_end is not None and (not isfinite(i.maximum_end) or not standby<=i.maximum_end<=cap
                or (i.required_end is not None and i.maximum_end<i.required_end)):
            raise ValueError("Invalid upper checkpoint")
        thermal=model if i.loss is None else ThermalModel(i.loss,model.gain,model.power)
        next_states={}
        for b,p in states.items():
            temp=p.temperatures[-1] if p.temperatures else water
            for duty in ((0,.25,.5,.75,1) if i.allowed else (0,)):
                duration=i.hours*duty
                coast=thermal.temperature(temp,i.ambient,i.hours-duration)
                end=thermal.temperature(coast,i.ambient,duration,1)
                if min(temp,coast,end)<standby-1e-8 or max(temp,coast,end)>cap+1e-8:
                    continue
                key=bucket(end)
                if i.required_end is not None and end<i.required_end-1e-8:
                    continue
                if i.maximum_end is not None and end>i.maximum_end+1e-8:
                    continue
                cost=p.cost+duration*model.power*i.price
                old=next_states.get(key)
                if old is None or cost<old.cost-1e-10 or (abs(cost-old.cost)<=1e-10 and end>old.temperatures[-1]):
                    next_states[key]=Plan(cost,p.heating_hours+(duration,),p.temperatures+(end,))
        states=next_states
        if not states: return None
    return min(states.values(),key=lambda p:p.cost)
