"""Pure, serializable session commands. All timestamps are UTC epoch seconds.

Commands change planning state only. No hardware access, no implicit occupancy
authorization, and no replay of expired temporary requests after restart.
"""
from dataclasses import dataclass, replace, asdict
from math import isfinite
from datetime import date
import re

MAX_SESSION=6*3600
MAX_FUTURE=14*86400

def number(x):
    return type(x) in (int,float) and isfinite(x)

@dataclass(frozen=True)
class Booking:
    id: str
    start: float
    end: float
    target: float
    original_end: float|None=None

    def __post_init__(self):
        if not isinstance(self.id,str) or not self.id or len(self.id)>128:
            raise ValueError("Invalid identity")
        if not all(number(x) for x in (self.start,self.end,self.target)) or not 300<=self.end-self.start<=MAX_SESSION or not 28<=self.target<=40:
            raise ValueError("Invalid booking")
        if self.original_end is not None and (not number(self.original_end) or not self.start+300<=self.original_end<=self.end):
            raise ValueError("Invalid original end")

@dataclass(frozen=True)
class State:
    revision: int=0
    paused: bool=False
    cancelled: tuple=()
    bookings: tuple=()
    pulse_id: str|None=None
    pulse_until: float|None=None
    boost_id: str|None=None
    boost_until: float|None=None
    scheduled_pulse_consumed: tuple=()
    telegram_receipts: tuple=()
    chlorine_added_at: float|None=None
    # Only explicit future cancellations can be undone; End/gesture/auto-finish never can.
    restorable: tuple=()

def encode(state):
    data=asdict(state)
    # Preserve the old on-disk shape until a future cancellation actually
    # requires the new metadata. A pre-dev.37 rollback with active metadata
    # requires restoring the pre-upgrade storage backup.
    if not state.restorable:
        data.pop("restorable")
    return data

def decode(raw):
    data=dict(raw)
    data["bookings"]=tuple(Booking(**b) for b in data.get("bookings",()))
    data["cancelled"]=tuple(data.get("cancelled",()))
    data["scheduled_pulse_consumed"]=tuple(data.get("scheduled_pulse_consumed",()))
    data["telegram_receipts"]=tuple(tuple(row) for row in data.get("telegram_receipts",()))
    data["restorable"]=tuple(tuple(row) for row in data.get("restorable",()))
    state=State(**data)
    if (len(state.restorable)>512 or any(len(row)!=2 or not isinstance(row[0],str)
            or row[0] not in state.cancelled or not number(row[1]) for row in state.restorable)
            or len(dict(state.restorable))!=len(state.restorable)):
        raise ValueError("Invalid restorable cancellations")
    if state.chlorine_added_at is not None and (not number(state.chlorine_added_at) or state.chlorine_added_at<0):
        raise ValueError("Invalid chlorine acknowledgement")
    if len(state.telegram_receipts)>2048 or any(len(row)!=2 or not isinstance(row[0],str) or len(row[0])!=64 or any(c not in "0123456789abcdef" for c in row[0]) or not number(row[1]) for row in state.telegram_receipts) or len(dict(state.telegram_receipts))!=len(state.telegram_receipts):
        raise ValueError("Invalid Telegram receipt ledger")
    if len(state.scheduled_pulse_consumed)>512 or len(set(state.scheduled_pulse_consumed))!=len(state.scheduled_pulse_consumed) or any(not isinstance(k,str) or not k or len(k)>128 for k in state.scheduled_pulse_consumed):
        raise ValueError("Invalid consumed pulse history")
    if type(state.revision) is not int or state.revision<0 or type(state.paused) is not bool:
        raise ValueError("Invalid state")
    if len(state.bookings)>100 or len(state.cancelled)>512 or len(set(state.cancelled))!=len(state.cancelled) or any(not isinstance(k,str) or not k or len(k)>128 for k in state.cancelled):
        raise ValueError("Invalid state bounds")
    if len({b.id for b in state.bookings})!=len(state.bookings):
        raise ValueError("Duplicate booking")
    for key,until in ((state.pulse_id,state.pulse_until),(state.boost_id,state.boost_until)):
        if (key is None)!=(until is None) or (key is not None and (not isinstance(key,str) or not key or not number(until))):
            raise ValueError("Invalid temporary request")
    return state

def effective(state, recurring, now):
    """Explicit one-off replacement uses the same occurrence identity."""
    items={b.id:b for b in recurring}
    items.update({b.id:b for b in state.bookings})
    result=sorted((b for b in items.values() if b.id not in state.cancelled and b.end>now),key=lambda b:(b.start,b.id))
    if any(a.end>b.start for a,b in zip(result,result[1:])):
        raise ValueError("Overlapping bookings")
    return tuple(result)

def expired(state,now):
    """Drop expired pulse/boost deadlines; never automatically re-arm."""
    changes={}
    for name in ("pulse","boost"):
        until=getattr(state,name+"_until")
        if until is not None and now>=until:
            changes.update({name+"_id":None,name+"_until":None})
    return replace(state,**changes)

DATED_RETENTION=30*86400
DATED_ID=re.compile(r"(\d{4}-\d{2}-\d{2}):([0-6]):([01])")

def dated_occurrence_retired(ident,now):
    """Only canonical calendar identities can expire without a booking record.

    Allow three extra UTC days for any home timezone and overnight booking.
    Unknown legacy identities remain protected; never evict live replay
    markers merely because a capacity limit is approaching.
    """
    match=DATED_ID.fullmatch(ident)
    if match is None:
        return False
    try:
        day=date.fromisoformat(match[1])
    except ValueError:
        return False
    if day.weekday()!=int(match[2]):
        return False
    boundary=((day-date(1970,1,1)).days+3)*86400
    return boundary<=now-DATED_RETENTION

def retained(state,now,recurring=()):
    """Retire completed records on an accepted mutation, never on a read."""
    if not number(now):
        raise ValueError("Invalid clock")
    state=expired(state,now)
    protected={state.pulse_id,state.boost_id}
    recent={b.id for b in (*recurring,*state.bookings) if b.end>now-86400}
    markers=set(state.cancelled)|set(state.scheduled_pulse_consumed)
    dated={key for key in markers|{b.id for b in state.bookings}
           if key not in protected and key not in recent and dated_occurrence_retired(key,now)}
    old_ids={b.id for b in state.bookings if b.end<=now-86400 and b.id not in protected and b.id not in recent
             and b.id.startswith(("once:","telegram:"))}
    retired=dated|old_ids
    return replace(state,bookings=tuple(b for b in state.bookings if b.id not in retired),
                   cancelled=tuple(k for k in state.cancelled if k not in retired),
                   scheduled_pulse_consumed=tuple(k for k in state.scheduled_pulse_consumed if k not in retired),
                   restorable=tuple(row for row in state.restorable
                                    if row[0] not in retired and row[1]>now))

def apply(state, command, now, recurring=(), *, expected_revision, **args):
    if not number(now) or type(expected_revision) is not int or expected_revision!=state.revision:
        raise ValueError("Stale revision or invalid clock")
    recurring=tuple(recurring)
    state=retained(state,now,recurring)
    protected={state.pulse_id,state.boost_id}
    current=effective(state,recurring,now)
    active=next((b for b in current if b.start<=now<b.end),None)
    upcoming=next((b for b in current if b.start>now),None)
    # A rendered current/next booking can expire while the page is open
    # without changing either stored revision. Named actions must never
    # apply to its successor merely because that successor is now current.
    if command in ("end","extend","boost","skip_next") and "id" in args:
        expected=upcoming if command=="skip_next" else active
        if expected is None or args["id"]!=expected.id:
            raise ValueError("Displayed booking is no longer current; refresh the planner")
    changes={}
    if command in ("pause","resume"):
        changes["paused"]=command=="pause"
        if command=="pause":
            changes.update(pulse_id=None,pulse_until=None,boost_id=None,boost_until=None)
    elif command in ("end","skip_next","cancel_booking"):
        # Ending is an action on the current session. Only an explicit future
        # cancellation is restorable; never turn a past End into a future skip.
        b=active if command=="end" else upcoming
        if command=="cancel_booking":
            b=next((x for x in current if x.id==args.get("id") and x.start>now),None)
        if b is None:
            raise ValueError("No matching session")
        changes["cancelled"]=tuple(dict.fromkeys((*state.cancelled,b.id)))
        if command!="end":
            changes["restorable"]=(*state.restorable,(b.id,b.start))
        # Skipping a future booking must not interrupt the current session's
        # bounded pulse or boost.
        for name in ("pulse","boost"):
            if getattr(state,name+"_id")==b.id:
                changes.update({name+"_id":None,name+"_until":None})
    elif command=="restore_booking":
        ident=args.get("id")
        candidate={b.id:b for b in recurring}
        candidate.update({b.id:b for b in state.bookings})
        b=candidate.get(ident)
        skipped=dict(state.restorable).get(ident)
        if state.paused or b is None or b.start<=now or skipped is None or skipped<=now or skipped!=b.start:
            raise ValueError("No matching future cancellation to restore")
        changes.update(cancelled=tuple(k for k in state.cancelled if k!=ident),
                       restorable=tuple(row for row in state.restorable if row[0]!=ident))
    elif command=="move_next":
        # Replace the exact next occurrence, rather than adding a second
        # booking or changing the repeating week. Keep duration and target.
        if (state.paused or upcoming is None or args.get("id")!=upcoming.id
                or upcoming.id in protected or upcoming.id in state.scheduled_pulse_consumed):
            raise ValueError("Displayed next session is no longer movable; refresh the planner")
        start=args["start"]
        if not number(start) or not now<start<=now+MAX_FUTURE:
            raise ValueError("Choose a future booking time within 14 days")
        updated=Booking(upcoming.id,start,start+upcoming.end-upcoming.start,upcoming.target)
        following=next((b for b in current if b.start>upcoming.start),None)
        if following is not None and updated.end>following.start:
            raise ValueError("Next session must finish before the following booking")
        changes["bookings"]=tuple(b for b in state.bookings if b.id!=upcoming.id)+(updated,)
    elif command=="edit_booking":
        ident=args.get("id")
        b=next((x for x in state.bookings if x.id==ident and x.id.startswith(("once:","telegram:"))
                and x.start>now and x.id not in state.cancelled),None)
        if state.paused or b is None or ident in protected or ident in state.scheduled_pulse_consumed:
            raise ValueError("No editable future one-off booking")
        start,minutes,target=args["start"],args["minutes"],args["target"]
        if not number(start) or not now<start<=now+MAX_FUTURE or not number(minutes) or not 5<=minutes<=360:
            raise ValueError("Invalid booking time")
        if not number(target) or not 28<=target<=40 or abs(target*2-round(target*2))>1e-6:
            raise ValueError("Use half-degree temperature increments")
        updated=Booking(ident,start,start+minutes*60,target)
        changes["bookings"]=tuple(updated if x.id==ident else x for x in state.bookings)
    elif command in ("use_now","ready_by"):
        if state.paused:
            raise ValueError("Resume before booking")
        ident=args["id"]
        start=now if command=="use_now" else args["start"]
        minutes=args.get("minutes",30)
        if not number(start) or not now<=start<=now+MAX_FUTURE or not number(minutes) or not 5<=minutes<=360:
            raise ValueError("Invalid booking time")
        if ident in {b.id for b in recurring}|{b.id for b in state.bookings}|set(state.cancelled):
            raise ValueError("Duplicate identity")
        target=args["target"]
        if not number(target) or abs(target*2-round(target*2))>1e-6:
            raise ValueError("Use half-degree temperature increments")
        b=Booking(ident,start,start+minutes*60,target)
        changes["bookings"]=(*state.bookings,b)
        if command=="use_now":
            changes.update(pulse_id=b.id,pulse_until=min(b.end,now+120))
    elif command=="extend":
        if active is None or state.paused:
            raise ValueError("No authorized active session")
        minutes=args.get("minutes",15)
        if not number(minutes) or not 1<=minutes<=60:
            raise ValueError("Invalid extension")
        b=replace(active,end=active.end+minutes*60,original_end=active.original_end if active.original_end is not None else active.end)
        changes["bookings"]=tuple(x for x in state.bookings if x.id!=b.id)+(b,)
    elif command=="scheduled_pulse":
        from .gestures import scheduled_pulse
        if (upcoming is None or active is not None or args.get("id")!=upcoming.id
                or args.get("commissioned") is not True or args.get("blocked") is not False
                or args.get("occupied") is not False or state.pulse_id is not None
                or not scheduled_pulse(now,upcoming.start,upcoming.end,
                    already_consumed=upcoming.id in state.scheduled_pulse_consumed,
                    paused=state.paused,commissioned=True)):
            raise ValueError("No eligible scheduled pulse")
        changes.update(pulse_id=upcoming.id,pulse_until=upcoming.start,
            scheduled_pulse_consumed=(*state.scheduled_pulse_consumed,upcoming.id))
    elif command=="interrupt_pulse":
        if state.pulse_id is None or args.get("id")!=state.pulse_id:
            raise ValueError("No matching pulse")
        changes.update(pulse_id=None,pulse_until=None)
    elif command=="gesture_finish":
        # The verified external event must identify a current or genuinely
        # preparing booking, not an unrelated session later in the week.
        b=active or upcoming
        if (args.get("verified") is not True or b is None or args.get("id")!=b.id
                or (active is None and args.get("preparing") is not True)):
            raise ValueError("No matching authorized session")
        changes["cancelled"]=tuple(dict.fromkeys((*state.cancelled,b.id)))
        changes.update(pulse_id=None,pulse_until=None,boost_id=None,boost_until=None)
    elif command=="auto_extend":
        # Internal command only; public service does not expose it.
        # Require current corroborated evidence and extend BEFORE expiry.
        if (active is None or state.paused or args.get("enabled") is not True
                or args.get("occupied") is not True or args.get("fresh") is not True
                or args.get("blocked") is not False or args.get("id")!=active.id):
            raise ValueError("No eligible automatic extension")
        if active.end-now>90:
            raise ValueError("Too early to extend")
        original=active.original_end if active.original_end is not None else active.end
        cap=min(original+1800,active.start+MAX_SESSION)
        if upcoming is not None:
            cap=min(cap,upcoming.start)
        end=min(active.end+300,cap)
        if end<=active.end:
            raise ValueError("Extension cap reached")
        b=replace(active,end=end,original_end=original)
        changes["bookings"]=tuple(x for x in state.bookings if x.id!=b.id)+(b,)
    elif command=="auto_finish":
        if (active is None or state.paused or args.get("enabled") is not True
                or args.get("confirmed_finish") is not True or args.get("fresh") is not True
                or args.get("blocked") is not False or args.get("id")!=active.id):
            raise ValueError("No eligible automatic finish")
        changes["cancelled"]=tuple(dict.fromkeys((*state.cancelled,active.id)))
        changes.update(pulse_id=None,pulse_until=None,boost_id=None,boost_until=None)
    elif command=="boost":
        if active is None or state.paused or state.boost_id is not None:
            raise ValueError("No eligible session or boost already active")
        changes.update(boost_id=active.id,boost_until=min(active.end,now+1800))
    else:
        raise ValueError("Unknown command")
    result=decode(encode(replace(state,revision=state.revision+1,**changes)))
    effective(result,recurring,now)
    return result

def temporary_flags(state,active,now,*,occupied=False,blocked=False):
    if active is None or state.paused or blocked or active.id in state.cancelled or not active.start<=now<active.end:
        return False,False
    return (not occupied and state.pulse_id==active.id and state.pulse_until is not None and now<state.pulse_until,
            state.boost_id==active.id and state.boost_until is not None and now<state.boost_until)
