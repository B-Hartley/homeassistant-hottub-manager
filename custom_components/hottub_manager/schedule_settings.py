"""Serializable, validated schedule settings for HA config entry options."""
from dataclasses import asdict, replace
from datetime import date, time, timedelta
from math import isfinite
from .schedule import Slot, default_week, validate_week, materialize

PROFILES = {"auto", "half_open_no_jets", "open_no_jets", "open_with_jets"}

def encode_slot(slot):
    row=asdict(slot)
    row["start"]=slot.start.isoformat(timespec="minutes")
    row["end"]=slot.end.isoformat(timespec="minutes")
    return row

def default_settings(target):
    return {"week":[dict(encode_slot(s),profile="auto") for s in default_week(target)],
            "overrides":{}}

def _clock(value):
    if not isinstance(value,str) or len(value)!=5:
        raise ValueError("Use HH:MM")
    result=time.fromisoformat(value)
    if result.isoformat(timespec="minutes")!=value or result.tzinfo:
        raise ValueError("Use local HH:MM")
    return result

def _slot(row, minimum, maximum):
    fields={"day","index","enabled","start","end","target","end_day_offset","profile"}
    if not isinstance(row,dict) or set(row)!=fields:
        raise ValueError("Invalid slot fields")
    if type(row["day"]) is not int or type(row["index"]) is not int:
        raise ValueError("Invalid slot identity")
    if type(row["target"]) not in (float,int) or not isfinite(row["target"]):
        raise ValueError("Invalid target")
    if not isinstance(row["profile"],str) or row["profile"] not in PROFILES:
        raise ValueError("Invalid profile")
    s=Slot(row["day"],row["index"],row["enabled"],_clock(row["start"]),_clock(row["end"]),row["target"],row["end_day_offset"])
    if type(s.enabled) is not bool or type(s.end_day_offset) is not int or s.end_day_offset not in (0,1):
        raise ValueError("Invalid slot")
    if not minimum<=s.target<=min(40,maximum) or not timedelta(minutes=5)<=s.duration<=timedelta(hours=6):
        raise ValueError("Unsupported temperature or duration")
    return s

def effective_week(settings, day, minimum, maximum):
    rows=settings["week"]
    overrides=settings["overrides"].get(day.isoformat(),{})
    return [_slot(dict(row,**overrides.get(str(row["index"]),{})) if row["day"]==day.weekday() else row,minimum,maximum) for row in rows]

def expand(settings, first, days, zone, minimum, maximum):
    if type(days) is not int or not 1<=days<=14:
        raise ValueError("Invalid horizon")
    result=[]
    for offset in range(days):
        day=first+timedelta(days=offset)
        result.extend(materialize(effective_week(settings,day,minimum,maximum),day,1,zone))
    result.sort(key=lambda o:o.start)
    if any(a.end>b.start for a,b in zip(result,result[1:])):
        raise ValueError("Overlapping effective occurrences")
    return result

def validate_settings(settings, minimum, maximum, zone):
    if not isinstance(settings,dict) or set(settings)!={"week","overrides"}:
        raise ValueError("Invalid schedule document")
    rows=settings["week"]
    if not isinstance(rows,list) or len(rows)!=14:
        raise ValueError("Expected fourteen rows")
    validate_week([_slot(r,minimum,maximum) for r in rows],minimum,maximum)
    overrides=settings["overrides"]
    if not isinstance(overrides,dict) or len(overrides)>366:
        raise ValueError("At most 366 date exceptions")
    allowed={"enabled","start","end","target","end_day_offset","profile"}
    for key,changes in overrides.items():
        day=date.fromisoformat(key)
        if key!=day.isoformat() or not 2000<=day.year<=2099 or not isinstance(changes,dict) or not set(changes)<={"0","1"}:
            raise ValueError("Invalid date exception")
        for patch in changes.values():
            if not isinstance(patch,dict) or not set(patch)<=allowed:
                raise ValueError("Invalid exception fields")
        expand(settings,day-timedelta(days=1),3,zone,minimum,maximum)
    return settings
