"""Validated copy-on-write schedule edits."""
from copy import deepcopy
from datetime import date,timedelta
from math import isfinite
from zoneinfo import ZoneInfo
from .schedule_settings import validate_settings,expand
from .session_bridge import occurrences

FIELDS={"enabled","start","end","target","end_day_offset","profile"}

def override_cutoff(now,zone):
    if now.utcoffset() is None:
        raise ValueError("Aware clock required")
    # Preserve the recent calendar, including overnight sessions and DST.
    return now.astimezone(ZoneInfo(zone)).date()-timedelta(days=33)

def prune_overrides(settings,now,zone):
    cutoff=override_cutoff(now,zone)
    result=deepcopy(settings)
    result["overrides"]={key:patch for key,patch in result["overrides"].items()
                         if date.fromisoformat(key)>=cutoff}
    return result

def edit(settings,scope,day,index,patch,minimum,maximum,zone,*,now=None):
    if type(index) is not int or index not in (0,1):
        raise ValueError("Invalid slot")
    result=prune_overrides(settings,now,zone) if now is not None else deepcopy(settings)
    if isinstance(patch,dict) and "target" in patch:
        target=patch["target"]
        if type(target) not in (int,float) or not isfinite(target) or not minimum<=target<=min(maximum,40) or abs(target*2-round(target*2))>1e-6:
            raise ValueError("Use supported half-degree temperature increments")
    if scope=="week":
        if type(day) is not int or not 0<=day<=6:
            raise ValueError("Invalid weekday")
        if not isinstance(patch,dict) or not patch or not set(patch)<=FIELDS:
            raise ValueError("Invalid patch")
        row=next(r for r in result["week"] if r["day"]==day and r["index"]==index)
        row.update(patch)
    elif scope=="date":
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:
            raise ValueError("Invalid date")
        if now is not None and patch is not None and date.fromisoformat(day)<override_cutoff(now,zone):
            raise ValueError("Date is outside the retained schedule history")
        if patch is None:
            changes=result["overrides"].get(day,{})
            changes.pop(str(index),None)
            if not changes: result["overrides"].pop(day,None)
        else:
            if not isinstance(patch,dict) or not patch or not set(patch)<=FIELDS:
                raise ValueError("Invalid patch")
            result["overrides"].setdefault(day,{}).setdefault(str(index),{}).update(patch)
    else:
        raise ValueError("Invalid scope")
    return validate_settings(result,minimum,maximum,zone)

def validate_live(settings,state,now,zone,minimum,maximum):
    first=now.astimezone(ZoneInfo(zone)).date()-timedelta(days=1)
    recurring=expand(settings,first,14,zone,minimum,maximum)
    recurring+=expand(settings,first+timedelta(days=14),3,zone,minimum,maximum)
    occurrences(state,recurring,now)
