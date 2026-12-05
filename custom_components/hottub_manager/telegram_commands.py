"""Strict, transport-independent Telegram command parsing.

This module is not an event listener and cannot authenticate Telegram users.
The caller must establish trusted bot/chat/sender identity before using it.
No physical writes, no generic service dispatch, no free-form AI interpretation.
"""
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from math import isfinite
import re
from zoneinfo import ZoneInfo

@dataclass(frozen=True)
class Request:
    action: str
    target: float|None=None
    start: datetime|None=None

def next_clock(now,zone,hour,minute):
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    tz=ZoneInfo(zone)
    local=now.astimezone(tz)
    for day in (local.date(),local.date()+timedelta(days=1)):
        start=datetime(day.year,day.month,day.day,hour,minute,tzinfo=tz,fold=0)
        # Reject nonexistent local times rather than silently shift a request.
        if start.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None)!=start.replace(tzinfo=None):
            if start.timestamp()>now.timestamp():
                raise ValueError("Requested local time does not exist")
            continue
        if start.timestamp()>now.timestamp():
            return start
    raise ValueError("No valid future time")

def temperature(value,minimum):
    t=float(value)
    if not isfinite(t) or not minimum<=t<=40 or abs(t*2-round(t*2))>1e-6:
        raise ValueError("Unsupported session temperature")
    return t

def parse(message,now,zone,*,minimum=35.5,normal_target=38.5):
    if not isinstance(message,str) or len(message)>160:
        raise ValueError("Unsupported command")
    if type(minimum) not in (int,float) or not isfinite(minimum) or not 28<=minimum<=40:
        raise ValueError("Invalid minimum")
    msg=" ".join(message.strip().lower().split())
    fixed={"/tub":"status","/hottub":"status","/hot tub":"status","tub":"status","hottub":"status","hot tub":"status",
           "/tub_sched_on":"resume","/tub_sched_off":"pause","/tub_set_time":"time_menu","/tub_set_temp":"temperature_menu",
           "/tub_temp_34":"end","/chlorine_added":"chlorine_ack"}
    if msg in fixed:
        return Request(fixed[msg])
    m=re.fullmatch(r"/tub_time_(08|16|19|20)",msg)
    if m:
        return Request("ready_by",temperature(normal_target,minimum),next_clock(now,zone,int(m[1]),0))
    m=re.fullmatch(r"/tub_temp_([0-9]{2}(?:\.5)?)",msg)
    if m:
        return Request("use_now",temperature(m[1],minimum))
    m=re.fullmatch(r"set (?:the )?(?:hot tub|hottub|tub) to ([0-9]{2}(?:\.5)?)\s*°?c at ([0-9]{2}):([0-9]{2})",msg)
    if m:
        return Request("ready_by",temperature(m[1],minimum),next_clock(now,zone,int(m[2]),int(m[3])))
    raise ValueError("Unsupported hot tub command")

def planner_args(request,*,request_id,revision):
    """Build bounded planner args; caller owns authenticated dispatch and replay protection."""
    if request.action not in ("use_now","ready_by","end","pause","resume"):
        raise ValueError("Not a planner mutation")
    if type(revision) is not int or revision<0:
        raise ValueError("Invalid revision")
    result={"command":request.action,"revision":revision}
    if request.action in ("use_now","ready_by"):
        if not isinstance(request_id,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}",request_id):
            raise ValueError("Invalid request identity")
        result.update(id="telegram:"+request_id,target=temperature(request.target,28),minutes=30)
        if request.action=="ready_by":
            if request.start is None or request.start.utcoffset() is None:
                raise ValueError("Aware start required")
            result["start"]=request.start.timestamp()
    return result
