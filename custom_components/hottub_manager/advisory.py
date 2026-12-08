"""Build aligned planning intervals and summarize an advisory plan."""
from datetime import timedelta, timezone
from dataclasses import replace
from math import isfinite
from zoneinfo import ZoneInfo
from .tariff_windows import tariff_at
from .tariff_plan import Interval,optimize,optimize_thermostat
from .octopus_rates import price_at

def forecast(model, water, ambient, now, sessions, zone, cheap, standard,
             events=(), profile_losses=None, standby=28, native_rates=(), *, heating=None, band=None, committed=None):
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
    opportunities=[]
    for a,b in zip(points,points[1:]):
        middle=a+(b-a)/2
        active=next((s for s in sessions if s.start<=middle<s.end),None)
        native=price_at(native_rates,middle) if native_rates else None
        if native_rates and native is None:
            return {"status":"native_rates_incomplete","target":None,"cost":None,"heat_start":None}
        tariff=tariff_at(middle.astimezone(tz),native if native is not None else cheap,
                         native if native is not None else standard,bookings,events,active is not None)
        loss=(profile_losses or {}).get(active.id) if active else None
        # Joined price-less Power Up is a preference, not a price. Only
        # eligible preheat for a real booking, never active comfort or standby.
        opportunities.append(bool(active is None and tariff.allowed and tariff.preheat_eligible
            and any(e.confirmed and e.kind=="up" and e.price is None and e.start<=middle<e.end for e in events)
            and not any(e.confirmed and e.kind in ("up","discount") and e.price is not None
                        and e.start<=middle<e.end for e in events)))
        # Arrival bounds remain strict. During use, permit a modest cooling
        # tolerance; a confirmed power-down overrides comfort maintenance.
        lower=checkpoints.get(b)
        upper=min(40,lower+.5) if lower is not None else None
        if active is not None and lower is None and tariff.allowed:
            lower=max(standby,active.target-.5)
            upper=min(40,active.target+.5)
        # Active shadow policy holds the requested comfort target. Forecast
        # that same thermostat program rather than inventing higher targets
        # to overcome its deadband. A blocked interval still requests standby.
        fixed=active.target if active is not None and band is not None else None
        minimum=max(standby,active.target-.5) if active is not None and tariff.allowed else None
        maximum=min(40,active.target+.5) if active is not None and tariff.allowed else None
        intervals.append(Interval((b-a).total_seconds()/3600,ambient,tariff.price,
                         tariff.allowed and tariff.preheat_eligible,lower,loss,upper,
                         fixed,minimum,maximum))
    # A phase ends at a booking, price or heating-permission boundary.
    # Ordinary preheat uses the booked temperature; storage and preparation
    # before a confirmed Power Down may choose a different half-degree target.
    if band is not None:
        start_index=0
        while start_index<len(intervals):
            first=intervals[start_index]
            if not first.allowed or first.fixed_target is not None:
                start_index+=1
                continue
            session=next((s for s in sessions if s.start>=points[start_index+1]),None)
            if session is None:
                start_index+=1
                continue
            stop=start_index+1
            while (stop<len(intervals) and points[stop]<session.start
                   and intervals[stop].allowed and intervals[stop].fixed_target is None
                   and intervals[stop].price==first.price):
                stop+=1
            boundary=points[stop]
            storage=(boundary<session.start and stop<len(intervals)
                     and intervals[stop].allowed and intervals[stop].price>first.price)
            down=any(e.confirmed and e.kind=="down" and e.start==boundary
                     and boundary<=session.start for e in events)
            choices=(standby,session.target)
            if storage or down:
                choices=tuple(x/2 for x in range(round(standby*2),81))
            # A verified, already-started objective is fixed for the remainder
            # of its original phase. Reject changed booking/tariff/event keys.
            if start_index==0 and committed is not None:
                key,_,target,started=committed
                down_events=tuple(sorted((e.start.timestamp(),e.end.timestamp()) for e in events
                    if e.confirmed and e.kind=="down" and e.end>now and e.start<=session.start))
                reason="power_down_preparation" if down else "stored_heat" if storage else "session_target"
                expected=(session.id,session.start.timestamp(),session.target,
                          boundary.timestamp(),first.price,down_events,reason,"thermostat")
                if started and key==expected and target in choices and target>standby:
                    choices=(target,)
            for index in range(start_index,stop):
                intervals[index]=replace(intervals[index],objective_targets=choices,
                                         objective_phase=start_index)
            start_index=stop
    def solve(rows):
        if band is not None:
            return optimize_thermostat(model,water,rows,heating,band,standby=standby)
        return optimize(model,water,rows,standby=standby)
    plan=solve(intervals)
    # Keep a conservative default: prefer additional Power Up consumption
    # only where it does not increase modeled gross cost. The alternate
    # search weighting is never a claimed tariff or reimbursement.
    opportunity_used=False
    if plan is not None and any(opportunities):
        alternate=solve([replace(i,price=i.price*.5) if flag else i
                         for i,flag in zip(intervals,opportunities)])
        if alternate is not None:
            gross=sum(h*model.power*i.price for h,i in zip(alternate.heating_hours,intervals))
            original=sum(h for h,flag in zip(plan.heating_hours,opportunities) if flag)
            shifted=sum(h for h,flag in zip(alternate.heating_hours,opportunities) if flag)
            if gross<=plan.cost+1e-8 and shifted>original+1e-8:
                plan=replace(alternate,cost=gross)
                opportunity_used=True
    if plan is None:
        return {"status":"active_session" if current else "infeasible",
                "target":current.target if current else None,"cost":None,"heat_start":None,
                "maintenance_forecast":"infeasible",
                "method":"thermostat" if band is not None else "ideal_duty"}
    first=next((i for i,h in enumerate(plan.heating_hours) if h>0),None)
    start=(points[first] if plan.targets else points[first+1]-timedelta(hours=plan.heating_hours[first])) if first is not None else None
    # Model duty cannot be translated safely into a physical thermostat target.
    # Only expose a suggestion when the first interval calls for immediate heating.
    timeline=[{"start":a.isoformat(),"end":b.isoformat(),"temperature":round(temp,2),
               "price":interval.price,"projected":any(r.projected and r.start<=a<r.end for r in native_rates),"heating_minutes":round(hours*60,2),"allowed":interval.allowed,
               "required_end":interval.required_end,"maximum_end":interval.maximum_end,"setpoint":plan.targets[index] if plan.targets else None,
               "power_up_opportunity":opportunities[index]}
              for index,(a,b,temp,interval,hours) in enumerate(zip(points,points[1:],plan.temperatures,intervals,plan.heating_hours))]
    return {"status":"active_session" if current else "advisory",
            "target":current.target if current else plan.targets[0] if plan.targets else None,
            "maintenance_forecast":"modeled",
            "power_up_preference_used":opportunity_used,"method":"thermostat" if plan.targets else "ideal_duty","cost":round(plan.cost,4),"heat_start":start,
            "timeline":timeline}
