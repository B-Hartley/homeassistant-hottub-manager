"""Read-only comparison for a single upcoming evening booking.

Use the existing analytic thermal model. This is a scenario, not a setpoint
program, and never changes native control. Constant ambient, no intermediate
use, no standby intervention or special electricity events are assumed.
"""
from datetime import datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo
from .native_schedule import valid_booking
from .target_program import number
from .tariff_windows import aware
from .thermal import ThermalModel,evening_candidates


def covered(rates,start,end,price):
    """Require exact, uninterrupted price coverage, even for projected rates."""
    cursor=start
    projected=False
    for row in sorted(rates,key=lambda r:r.start):
        if row.end<=start or row.start>=end:
            continue
        if row.start>cursor or (row.start<cursor and cursor!=start) or row.price!=price:
            return None
        projected=projected or row.projected
        cursor=min(end,row.end)
    return projected if cursor==end else None


def compare_evening(now,session,*,zone,water,water_basis,ambient,model,power,
                    cheap,standard,rates,events,eligible):
    """Compare heating late with overnight storage up to the existing 40°C cap."""
    def result(status,**values):
        return {"evening_comparison_status":status,**values}
    if not aware(now) or not valid_booking(session):
        return result("no_booking")
    tz=ZoneInfo(zone)
    local=session.start.astimezone(tz)
    start=session.start.astimezone(timezone.utc)
    night_end=datetime.combine(local.date(),time(5,30),tz).astimezone(timezone.utc)
    night_start=datetime.combine(local.date()-timedelta(days=1),time(23,30),tz).astimezone(timezone.utc)
    now=now.astimezone(timezone.utc)
    if not (time(16)<=local.time()<time(22) and night_start-timedelta(hours=4)<=now<night_end):
        return result("outside_evening_comparison_window")
    if not eligible:
        return result("conditions_unverified")
    if (water_basis not in ("qualified_water_with_allowance","provisional_cooling_lower")
            or not number(water,28,40) or not number(ambient,-20,35)):
        return result("water_or_ambient_unverified")
    if (not number(model.get("loss"),.0001,.2) or not number(model.get("gain"),.1,10)
            or model.get("cooling_count",0)<3 or model.get("heating_count",0)<3
            or not number(power,.1,20)):
        return result("model_unavailable")
    if not (number(cheap,0,10) and number(standard,0,10) and cheap<standard):
        return result("tariff_unavailable")
    begin=max(now,night_start)
    if any(e.confirmed and e.start.timestamp()<start.timestamp() and e.end.timestamp()>now.timestamp()
           for e in events):
        return result("special_event_excluded")
    night_coverage=covered(rates,begin,night_end,cheap)
    day_coverage=covered(rates,night_end,start,standard)
    if night_coverage is None or day_coverage is None:
        return result("tariff_coverage_incomplete")
    thermal=ThermalModel(model["loss"],model["gain"],power)
    # Before the cheap window, predict natural cooling only. Refuse scenarios
    # that require modelling native standby heat or an intermediate booking.
    initial=thermal.temperature(water,ambient,(begin-now).total_seconds()/3600)
    night_hours=(night_end-begin).total_seconds()/3600
    day_hours=(start-night_end).total_seconds()/3600
    natural=thermal.temperature(initial,ambient,night_hours)
    if min(initial,natural,thermal.temperature(natural,ambient,day_hours))<28:
        return result("standby_heat_not_modelled")
    try:
        candidates=evening_candidates(thermal,initial,ambient,session.target,cheap,standard,
                                      night_hours=night_hours,later_hours=day_hours)
    except ValueError:
        return result("model_unavailable")
    baseline=next((c for c in candidates if c.overnight_hours==0),None)
    if not candidates or baseline is None:
        return result("comparison_infeasible")
    best=candidates[0]
    values={"evening_booking_start":start,"evening_night_end":night_end,
            "evening_comparison_basis":water_basis,
            "evening_tariff_projected":night_coverage or day_coverage,
            "evening_no_overnight_cost":baseline.cost,
            "evening_no_overnight_kwh":baseline.topup_hours*power,
            "evening_best_cost":best.cost,
            "evening_best_kwh":(best.overnight_hours+best.topup_hours)*power,
            "evening_saving":max(0,baseline.cost-best.cost),
            "evening_cutoff":best.cutoff if best.overnight_hours>0 else None,
            "evening_coast_temperature":best.evening_unheated,
            "evening_overnight_hours":best.overnight_hours,
            "evening_topup_hours":best.topup_hours}
    for key,cutoff in (("booked",session.target),("max",40)):
        candidate=next((c for c in candidates if c.cutoff==cutoff),None)
        if candidate is not None:
            values["evening_"+key+"_cost"]=candidate.cost
    return result("advisory",**values)
