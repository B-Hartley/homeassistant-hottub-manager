"""Conservative deadline-based advisory when economic inputs are absent."""
from datetime import timedelta
from math import isfinite
from zoneinfo import ZoneInfo
from .tariff_windows import tariff_at,aware

def fallback(now,session,water,net_rate,zone,events=()):
    result={"status":"fallback","target":28,"cost":None,"heat_start":None,
            "method":"configured_rate"}
    if not aware(now):
        return {**result,"status":"fallback_unavailable","target":None}
    if session is None:
        return {**result,"status":"no_booking","method":None}
    if not aware(session.start) or not aware(session.end) or not 28<=session.target<=40 or abs(session.target*2-round(session.target*2))>1e-8:
        return {**result,"status":"fallback_unavailable","target":None}
    if session.end<=now:
        return {**result,"status":"no_booking","method":None}
    if type(water) not in (int,float) or not isfinite(water) or not 28<=water<=40 or type(net_rate) not in (int,float) or not isfinite(net_rate) or not .1<=net_rate<=10:
        return {**result,"status":"fallback_unavailable","target":None}
    tz=ZoneInfo(zone)
    active=session.start<=now<session.end
    tariff=tariff_at(now.astimezone(tz),0,0,{session.start.astimezone(tz).date()},events,active)
    # Include a modest 15-minute preparation allowance; don't try to
    # reach a higher temperature to compensate for unavailable evidence.
    duration=timedelta(hours=max(0,session.target-water)/net_rate,minutes=15)
    due=session.start-duration
    result["heat_start"]=due
    if tariff.allowed and tariff.preheat_eligible and (active or now>=due):
        result["target"]=session.target
    return result
