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
    fixed_target: float|None=None
    minimum_during: float|None=None
    maximum_during: float|None=None
    objective_targets: tuple=()
    objective_phase: int|None=None

@dataclass(frozen=True)
class Plan:
    cost: float
    heating_hours: tuple
    temperatures: tuple
    targets: tuple=()

def _retain(states,key,plan,refine,*,prefer_warm=True):
    """Keep cost and both temperature extremes in each bounded bucket.

    A slightly warmer, more expensive path can be the only one able to
    reach a later deadline. A cooler path can be needed for an upper
    comfort limit. Neither is dominated merely by sharing a bucket.
    """
    previous=states.get(key)
    if previous is None:
        states[key]=(plan,)
        return
    cheapest=previous[0]
    if (plan.cost<cheapest.cost-1e-10 or
            (prefer_warm and abs(plan.cost-cheapest.cost)<=1e-10 and
             plan.temperatures[-1]>cheapest.temperatures[-1])):
        cheapest=plan
    if not refine:
        states[key]=(cheapest,)
        return
    candidates=previous+(plan,)
    coolest=min(candidates,key=lambda p:(p.temperatures[-1],p.cost))
    warmest=max(candidates,key=lambda p:(p.temperatures[-1],-p.cost))
    retained=[]
    for candidate in (cheapest,coolest,warmest):
        if all(candidate is not item for item in retained):
            retained.append(candidate)
    states[key]=tuple(retained)

def _path_bounds(interval,standby,cap):
    """Optional comfort limits apply throughout an interval, not just its end."""
    for limit in (interval.minimum_during,interval.maximum_during):
        if limit is not None and (type(limit) not in (int,float) or
                not isfinite(limit) or not standby<=limit<=cap):
            raise ValueError("Invalid interval comfort bound")
    lower=standby if interval.minimum_during is None else interval.minimum_during
    upper=cap if interval.maximum_during is None else interval.maximum_during
    if lower>upper:
        raise ValueError("Reversed interval comfort bounds")
    return lower,upper

def optimize(model, water, intervals, *, standby=28, cap=40, step=.1):
    """Approximate minimum modeled cost, with exact late-heating refinements.
    Search off/full-on/quarter-duty actions and exact checkpoint duty, then
    refine feasible constant-price periods without raising their cost.
    Bucket pruning may discard useful alternatives; returned paths remain feasible.
    Heating is assumed to occur at the end of each interval.
    Retry an unsuccessful search with cost and temperature extremes retained.
    None means no feasible path was found, not proof of physical impossibility.
    """
    intervals=tuple(intervals)
    _validate_ideal_inputs(model,water,intervals,standby,cap,step)
    plan=_optimize(model,water,intervals,standby,cap,step,False)
    if plan is None:
        plan=_optimize(model,water,intervals,standby,cap,step,True)
    exact=flat_rate_candidate(model,water,intervals,standby=standby,cap=cap)
    if exact is not None and (plan is None or exact.cost<=plan.cost+1e-10):
        plan=exact
    return (_refine_flat_periods(model,water,intervals,plan,standby,cap)
            if plan is not None else None)

def _validate_ideal_inputs(model,water,intervals,standby,cap,step):
    """Validate the whole horizon even if an earlier checkpoint is infeasible."""
    if not 1<=len(intervals)<=576 or not all(isfinite(x) for x in (water,standby,cap,step)) or not 0<=standby<=cap<=40 or not .05<=step<=1 or not standby<=water<=cap:
        raise ValueError("Invalid planning inputs")
    for i in intervals:
        if not all(isfinite(x) for x in (i.hours,i.ambient,i.price)) or not 0<i.hours<=1 or i.price<0 or type(i.allowed) is not bool:
            raise ValueError("Invalid interval")
        if i.required_end is not None and (not isfinite(i.required_end) or not standby<=i.required_end<=cap):
            raise ValueError("Invalid checkpoint")
        if i.maximum_end is not None and (not isfinite(i.maximum_end) or not standby<=i.maximum_end<=cap
                or (i.required_end is not None and i.maximum_end<i.required_end)):
            raise ValueError("Invalid upper checkpoint")
        if i.fixed_target is not None:
            raise ValueError("Fixed targets require a thermostat model")
        _path_bounds(i,standby,cap)
        if i.loss is not None:
            ThermalModel(i.loss,model.gain,model.power)

def _late_heat_period(model,water,intervals,target,standby,cap):
    """Replay a continuous final heating spell against every original bound."""
    first=intervals[0]
    thermal=model if first.loss is None else ThermalModel(first.loss,model.gain,model.power)
    total=sum(i.hours for i in intervals)
    try:
        duration=0. if target is None else thermal.late_heat(water,first.ambient,total,target)[0]
    except ValueError:
        return None
    temperatures=[]
    durations=[]
    temp=water
    remaining=total
    cost=0.
    for i in intervals:
        heat=max(0.,min(i.hours,duration-(remaining-i.hours)))
        # Roundoff in a coast-only endpoint must not invent an early heat start.
        if heat<1e-10:
            heat=0.
        coast=thermal.temperature(temp,i.ambient,i.hours-heat)
        end=thermal.temperature(coast,i.ambient,heat,1)
        lower,upper=_path_bounds(i,standby,cap)
        if (min(temp,coast,end)<lower-1e-8 or max(temp,coast,end)>upper+1e-8
            or (i.required_end is not None and end<i.required_end-1e-8)
            or (i.maximum_end is not None and end>i.maximum_end+1e-8)):
            return None
        durations.append(heat)
        temperatures.append(end)
        cost+=heat*model.power*i.price
        temp=end
        remaining-=i.hours
    return Plan(cost,tuple(durations),tuple(temperatures))

def _refine_flat_periods(model,water,intervals,plan,standby,cap):
    """Delay heat within one tariff period while retaining its chosen endpoint.

    The discrete search still chooses stored heat across tariff changes. This
    refinement cannot move heat across a price, permission, model or deadline
    boundary. A candidate is accepted only after replaying all comfort bounds
    and confirming that its modeled cost does not increase.
    """
    def eligible(i):
        return (i.allowed and i.fixed_target is None and not i.objective_targets
                and i.objective_phase is None)
    durations=[]
    temperatures=[]
    cost=0.
    start=0
    temp=water
    while start<len(intervals):
        first=intervals[start]
        stop=start+1
        if eligible(first):
            while (stop<len(intervals) and intervals[stop-1].required_end is None
                   and eligible(intervals[stop])
                   and (intervals[stop].price,intervals[stop].ambient,intervals[stop].loss)
                   ==(first.price,first.ambient,first.loss)):
                stop+=1
        period=intervals[start:stop]
        old_hours=plan.heating_hours[start:stop]
        old_cost=sum(h*model.power*i.price for h,i in zip(old_hours,period))
        target=plan.temperatures[stop-1]
        candidate=(_late_heat_period(model,temp,period,target,standby,cap)
                   if eligible(first) else None)
        if (candidate is not None and candidate.cost<=old_cost+1e-10
            and sum(candidate.heating_hours)<=sum(old_hours)+1e-10
            and abs(candidate.temperatures[-1]-target)<=1e-8):
            durations.extend(candidate.heating_hours)
            temperatures.extend(candidate.temperatures)
            cost+=candidate.cost
        else:
            durations.extend(old_hours)
            temperatures.extend(plan.temperatures[start:stop])
            cost+=old_cost
        temp=temperatures[-1]
        start=stop
    return Plan(cost,tuple(durations),tuple(temperatures))

def flat_rate_candidate(model,water,intervals,*,standby=28,cap=40):
    """Analytic latest-heat candidate between successive temperature deadlines.

    Only homogeneous, fully permitted periods qualify. Replay every original
    interval and comfort bound; otherwise defer to the general optimizer.
    """
    if not intervals:
        return None
    first=intervals[0]
    if any(i.price!=first.price or i.ambient!=first.ambient or
           i.loss!=first.loss or not i.allowed or i.fixed_target is not None
           or i.objective_targets or i.objective_phase is not None
           for i in intervals):
        return None
    temperatures=[]
    durations=[]
    temp=water
    start=0
    cost=0.
    while start<len(intervals):
        stop=next((j+1 for j in range(start,len(intervals))
                   if intervals[j].required_end is not None),len(intervals))
        phase=intervals[start:stop]
        candidate=_late_heat_period(model,temp,phase,phase[-1].required_end,standby,cap)
        if candidate is None:
            return None
        durations.extend(candidate.heating_hours)
        temperatures.extend(candidate.temperatures)
        cost+=candidate.cost
        temp=temperatures[-1]
        start=stop
    return Plan(cost,tuple(durations),tuple(temperatures))

def _optimize(model,water,intervals,standby,cap,step,refine):
    def bucket(t): return floor(t/step+1e-8)
    states={bucket(water):(Plan(0,(),()),)}
    for i in intervals:
        lower,upper=_path_bounds(i,standby,cap)
        thermal=model if i.loss is None else ThermalModel(i.loss,model.gain,model.power)
        next_states={}
        for p in (p for group in states.values() for p in group):
            temp=p.temperatures[-1] if p.temperatures else water
            # Fixed quarter-duty steps make a partial first interval an
            # artificially cheap source of fractional heat. Include exact
            # checkpoint-reaching durations to avoid buying a whole extra
            # quarter-step merely to meet a temperature constraint.
            durations={i.hours*d for d in ((0,.25,.5,.75,1) if i.allowed else (0,))}
            if i.allowed and i.required_end is not None:
                cold=thermal.temperature(temp,i.ambient,i.hours)
                hot=thermal.temperature(temp,i.ambient,i.hours,1)
                if cold<i.required_end<=hot:
                    lo,hi=0.,i.hours
                    for _ in range(24):
                        mid=(lo+hi)/2
                        coast=thermal.temperature(temp,i.ambient,i.hours-mid)
                        end=thermal.temperature(coast,i.ambient,mid,1)
                        if end<i.required_end:
                            lo=mid
                        else:
                            hi=mid
                    durations.add(hi)
            for duration in sorted(durations):
                coast=thermal.temperature(temp,i.ambient,i.hours-duration)
                end=thermal.temperature(coast,i.ambient,duration,1)
                if min(temp,coast,end)<lower-1e-8 or max(temp,coast,end)>upper+1e-8:
                    continue
                key=bucket(end)
                if i.required_end is not None and end<i.required_end-1e-8:
                    continue
                if i.maximum_end is not None and end>i.maximum_end+1e-8:
                    continue
                cost=p.cost+duration*model.power*i.price
                _retain(next_states,key,Plan(cost,p.heating_hours+(duration,),p.temperatures+(end,)),refine)
        states=next_states
        if not states: return None
    return min((p for group in states.values() for p in group),key=lambda p:p.cost)


def optimize_thermostat(model,water,intervals,heating,band,*,standby=28,cap=40,step=.2):
    """Approximate cost search over actual half-degree thermostat settings.

    Retain temperature AND heater state in each bucket. Use the same
    simulator for cost and temperature; no fractional-duty translation.
    A blocked interval requests standby only (native protection remains).
    An unsuccessful cheap search gets one bounded refinement retry.
    """
    intervals=tuple(intervals)
    plan=_optimize_thermostat(model,water,intervals,heating,band,standby,cap,step,False)
    return plan if plan is not None else _optimize_thermostat(model,water,intervals,heating,band,standby,cap,step,True)

def _optimize_thermostat(model,water,intervals,heating,band,standby,cap,step,refine):
    from .thermostat_model import simulate,Hysteresis
    if not isinstance(band,Hysteresis) or type(heating) is not bool or not 1<=len(intervals)<=576 or not standby<=water<=cap<=40 or not .05<=step<=1:
        raise ValueError("Invalid thermostat planning inputs")
    states={(floor(water/step+1e-8),heating,None):(Plan(0,(),(),()),)}
    previous_phase=None
    for i in intervals:
        if not all(isfinite(x) for x in (i.hours,i.ambient,i.price)) or not 0<i.hours<=1 or i.price<0 or type(i.allowed) is not bool:
            raise ValueError("Invalid interval")
        for limit in (i.required_end,i.maximum_end):
            if limit is not None and (not isfinite(limit) or not standby<=limit<=cap):
                raise ValueError("Invalid checkpoint")
        if i.required_end is not None and i.maximum_end is not None and i.required_end>i.maximum_end:
            raise ValueError("Reversed checkpoint")
        if i.fixed_target is not None and (type(i.fixed_target) not in (int,float) or
                not isfinite(i.fixed_target) or not standby<=i.fixed_target<=cap or
                abs(i.fixed_target*2-round(i.fixed_target*2))>1e-8):
            raise ValueError("Invalid fixed thermostat target")
        lower,upper=_path_bounds(i,standby,cap)
        thermal=model if i.loss is None else ThermalModel(i.loss,model.gain,model.power)
        next_states={}
        targets=((round(i.fixed_target*2),) if i.fixed_target is not None else
                 range(round(standby*2),floor(cap*2)+1)) if i.allowed else (round(standby*2),)
        if i.objective_targets and i.allowed and i.fixed_target is None:
            if any(type(t) not in (int,float) or not isfinite(t) or not standby<=t<=cap
                   or abs(t*2-round(t*2))>1e-8 for t in i.objective_targets):
                raise ValueError("Invalid objective target")
            targets=tuple(round(t*2) for t in i.objective_targets)
        for on,committed,p in ((key[1],key[2],p) for key,group in states.items() for p in group):
            temp=p.temperatures[-1] if p.temperatures else water
            if not lower-1e-8<=temp<=upper+1e-8:
                continue
            for target in targets:
                target=target/2
                if (i.objective_phase is not None and i.objective_phase==previous_phase
                        and committed is not None and committed>standby and target!=committed):
                    continue
                t=temp; h=on; used=0.; remaining=i.hours*60
                while remaining>1e-8:
                    dt=min(1.,remaining)
                    t,h,u=simulate(thermal,t,i.ambient,target,h,dt,band)
                    used+=u;remaining-=dt
                    if not lower-1e-8<=t<=upper+1e-8: break
                if remaining>1e-8 or not lower-1e-8<=t<=upper+1e-8: continue
                if i.required_end is not None and t<i.required_end-1e-8: continue
                if i.maximum_end is not None and t>i.maximum_end+1e-8: continue
                cost=p.cost+used/60*model.power*i.price
                key=(floor(t/step+1e-8),h,target if i.objective_phase is not None else None)
                _retain(next_states,key,Plan(cost,p.heating_hours+(used/60,),p.temperatures+(t,),p.targets+(target,)),refine,prefer_warm=False)
        previous_phase=i.objective_phase
        states=next_states
        if not states: return None
    return min((p for group in states.values() for p in group),key=lambda p:p.cost)
