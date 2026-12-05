"""Transport-independent Telegram planning dispatch.

Only a trusted adapter may construct an Event. This is not a registered HA
service and cannot authenticate arbitrary event payloads. Commit the replay
receipt and changed session state together, before confirming success.
"""
from dataclasses import dataclass,replace
from datetime import datetime
from hashlib import sha256
from math import isfinite
from .telegram_commands import parse,planner_args
from .session_state import apply

MAX_AGE=120
MAX_RECEIPTS=2048

@dataclass(frozen=True)
class Event:
    bot: str
    chat: int
    sender: int
    update_id: str
    timestamp: float
    message: str

@dataclass(frozen=True)
class Outcome:
    status: str
    action: str|None=None
    revision: int|None=None

def authorize(event,allowed,now):
    if not isinstance(event,Event) or not isinstance(event.bot,str) or not event.bot or len(event.bot)>128:
        return False
    if type(event.chat) is not int or type(event.sender) is not int or event.sender<=0 or event.chat==0:
        return False
    if not isinstance(event.update_id,str) or not 1<=len(event.update_id)<=128:
        return False
    if type(event.timestamp) not in (int,float) or not isfinite(event.timestamp):
        return False
    return (event.bot,event.chat,event.sender) in allowed and 0<=now-event.timestamp<=MAX_AGE

def dispatch(state,recurring,event,allowed,now,zone,*,minimum=35.5,normal_target=38.5):
    """Return a proposed atomic state transition; no I/O or device access."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    stamp=now.timestamp()
    if not authorize(event,allowed,stamp):
        return state,Outcome("unauthorized_or_stale")
    # Length-delimited fields avoid ambiguous concatenation. No private
    # Telegram IDs or text are stored in receipts.
    key=sha256(repr((event.bot,event.update_id)).encode()).hexdigest()
    receipts=dict(state.telegram_receipts)
    if key in receipts:
        return state,Outcome("duplicate")
    request=parse(event.message,now,zone,minimum=minimum,normal_target=normal_target)
    if request.action in ("status","time_menu","temperature_menu"):
        return state,Outcome("read_only",request.action,state.revision)
    # Retain receipts until any original event is too old to authorize.
    # Reject rather than evict live receipts during a flood.
    receipts={k:v for k,v in receipts.items() if v>=stamp-MAX_AGE}
    if len(receipts)>=MAX_RECEIPTS:
        return state,Outcome("receipt_capacity")
    if request.action=="chlorine_ack":
        # This records an acknowledgement, never doses chemicals.
        updated=replace(state,chlorine_added_at=max(state.chlorine_added_at or 0,event.timestamp),revision=state.revision+1)
    else:
        args=planner_args(request,request_id=key,revision=state.revision)
        cmd=args.pop("command")
        revision=args.pop("revision")
        updated=apply(state,cmd,stamp,recurring,expected_revision=revision,**args)
    receipts[key]=event.timestamp
    updated=replace(updated,telegram_receipts=tuple(sorted(receipts.items())))
    return updated,Outcome("accepted",request.action,updated.revision)
