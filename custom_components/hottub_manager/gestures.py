"""Pure manual gesture recognition and non-replaying pulse eligibility.

Only explicitly attributed external changes can produce a gesture.
An unknown origin is never treated as a human command.
"""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class PendingWrite:
    target: float
    sent_at: float
    expires_at: float

def gesture(previous, current, now, *, origin, pending=None,
            finish_threshold=35.5, use_threshold=39.5):
    if not all(type(v) in (int,float) and isfinite(v)
               for v in (previous,current,now,finish_threshold,use_threshold)):
        return None
    if not 28<=finish_threshold<use_threshold<=40 or not 10<=current<=40:
        return None
    if previous==current or origin!="verified_external":
        return None
    if pending is not None and pending.sent_at<=now<=pending.expires_at:
        # Suppress attribution while an outstanding write could explain
        # this observation, even if the reported target differs.
        return None
    if current<finish_threshold:
        return "finish"
    if current>use_threshold:
        return "use_now"
    return None

def scheduled_pulse(now, start, end, *, already_consumed=False,
                    blocked=False, occupied=False, paused=False,
                    commissioned=False):
    """Return eligibility only; caller durably consumes before issuing writes.

    A missed window is never replayed. Pulse ends at the original session start.
    """
    if not all(type(v) in (int,float) and isfinite(v) for v in (now,start,end)):
        return False
    return (commissioned and not already_consumed and not blocked
            and not occupied and not paused and start<end
            and start-120<=now<start)

def pulse_deadline(now,start,end):
    if not all(type(v) in (int,float) and isfinite(v) for v in (now,start,end)):
        raise ValueError("Invalid pulse deadline")
    if not start-120<=now<start<end:
        raise ValueError("Outside scheduled pulse window")
    return start
