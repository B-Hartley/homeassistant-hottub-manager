"""Build aligned planning intervals and summarize an advisory plan."""
from datetime import timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo
from .tariff_windows import tariff_at
from .tariff_plan import Interval,optimize,optimize_thermostat
from .octopus_rates import price_at

def forecast(model, water, ambient, now, sessions, zone, cheap, standard,
             events=(), profile_losses=None, standby=28, native_rates=(), *, heating=None, band=None):
    """Plan through session ends within the next 24 hours, using fixed ambient.
    Session starts and ends, event edges and local tariff edges split intervals.
    No comfort heating overnight without an eligible booking.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    if not all(isfinite(v) for v in (water,ambient,cheap,standard)):
        raise ValueError("Invalid forecast inputs")
    now=now.astimezone(timezone.utc)
    tz=ZoneInfo(zone)
    sessions=tuple(s for s in sessions if s.end>now and s.start<now+timedelta(hours=24))
    if not sessions:
        return {"status":"no_booking","target":standby,"cost":0,"heat_start":None}
    current=next((s for s in sessions if s.start<=now<s.end),None)
    end=min(max(s.end for s in sessions),now+timedelta(hours=24))
    boundaries={now,end}
    cursor=now.replace(second=0,microsecond=0)
    cursor+=timedelta(minutes=15-cursor.minute%15)
    while cursor<end:
        boundaries.add(cursor)
        cursor+=timedelta(minutes=15)
    for s in sessions:
        boundaries.update(t for t in (s.start,s.end) if now<t<end)
    for e in events:
        boundaries.update(t.astimezone(timezone.utc) for t in (e.start,e.end) if now<t<end)
    for r in native_rates:
        boundaries.update(t for t in (r.start,r.end) if now<t<end)
    points=sorted(boundaries)
    bookings={s.start.astimezone(tz).date() for s in sessions}
    checkpoints={s.start:s.target for s in sessions}
    intervals=[]
    for a,b in zip(points,points[1:]):
        middle=a+(b-a)/2
        active=next((s for s in sessions if s.start<=middle<s.end),None)
        native=price_at(native_rates,middle) if native_rates else None
        if native_rates and native is None:
            return {"status":"native_rates_incomplete","target":None,"cost":None,"heat_start":None}
        tariff=tariff_at(middle.astimezone(tz),native if native is not None else cheap,
                         native if native is not None else standard,bookings,events,active is not None)
        loss=(profile_losses or {}).get(active.id) if active else None
        # Arrival bounds remain strict. During use, permit a modest cooling
        # tolerance; a confirmed power-down overrides comfort maintenance.
        lower=checkpoints.get(b)
        upper=min(40,lower+.5) if lower is not None else None
        if active is not None and lower is None and tariff.allowed:
            lower=max(standby,active.target-.5)
            upper=min(40,active.target+.5)
        intervals.append(Interval((b-a).total_seconds()/3600,ambient,tariff.price,
                         tariff.allowed and tariff.preheat_eligible,lower,loss,upper))
    if band is not None:
        plan=optimize_thermostat(model,water,intervals,heating,band,standby=standby)
    else:
        plan=optimize(model,water,intervals,standby=standby)
    if plan is None:
        return {"status":"active_session" if current else "infeasible",
                "target":current.target if current else None,"cost":None,"heat_start":None,
                "maintenance_forecast":"infeasible"}
    first=next((i for i,h in enumerate(plan.heating_hours) if h>0),None)
    start=(points[first] if plan.targets else points[first+1]-timedelta(hours=plan.heating_hours[first])) if first is not None else None
    # Model duty cannot be translated safely into a physical thermostat target.
    # Only expose a suggestion when the first interval calls for immediate heating.
    timeline=[{"start":a.isoformat(),"end":b.isoformat(),"temperature":round(temp,2),
               "price":interval.price,"projected":any(r.projected and r.start<=a<r.end for r in native_rates),"heating_minutes":round(hours*60,2),"allowed":interval.allowed,
               "required_end":interval.required_end,"maximum_end":interval.maximum_end,"setpoint":plan.targets[index] if plan.targets else None}
              for index,(a,b,temp,interval,hours) in enumerate(zip(points,points[1:],plan.temperatures,intervals,plan.heating_hours))]
    return {"status":"active_session" if current else "advisory",
            "target":current.target if current else plan.targets[0] if plan.targets else None,
            "maintenance_forecast":"modeled","method":"thermostat" if plan.targets else "ideal_duty","cost":round(plan.cost,4),"heat_start":start,
            "timeline":timeline}
