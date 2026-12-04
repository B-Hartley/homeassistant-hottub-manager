"""Pure activity inference. Unknown inputs must remain unknown."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

class Profile(str, Enum):
    AUTO = "auto"
    QUICK = "half_open_no_jets"
    FULL = "open_no_jets"
    JETS = "open_with_jets"

class Activity(str, Enum):
    UNKNOWN = "unknown"
    IDLE = "idle"
    PREPARING = "preparing"
    OCCUPIED = "occupied"
    POSSIBLY_FINISHED = "possibly_finished"

@dataclass(frozen=True)
class Signals:
    lid: str | None = None
    people: bool | None = None
    jets: bool | None = None
    lights: bool | None = None
    patio_motion: bool | None = None
    garage_motion: bool | None = None
    conservatory_door: bool | None = None
    garage_door: bool | None = None
    circulation: bool | None = None

def classify(s: Signals, previously_occupied=False):
    if s.people is True:
        return Activity.OCCUPIED
    if previously_occupied and s.people is False and s.lid == "closed" and s.jets is False:
        return Activity.POSSIBLY_FINISHED
    if s.lid in ("open","half_open") and any(v is True for v in
        (s.jets,s.lights,s.patio_motion,s.garage_motion,s.conservatory_door,s.garage_door)):
        return Activity.PREPARING
    if s.people is False and s.lid == "closed":
        return Activity.IDLE
    return Activity.UNKNOWN

def observed_profile(s: Signals):
    if s.lid == "half_open" and s.jets is False:
        return Profile.QUICK
    if s.lid == "open" and s.jets is True:
        return Profile.JETS
    if s.lid == "open" and s.jets is False:
        return Profile.FULL
    return Profile.AUTO

def extension_end(*, now: datetime, scheduled_end: datetime, activity: Activity,
                  manual_finished: bool, blocked: bool, enabled: bool,
                  max_extension_minutes: int = 30,
                  next_session_start: datetime | None = None):
    """Only extend a known session; never independently authorize heating."""
    if not 0 <= max_extension_minutes <= 120:
        raise ValueError("Invalid extension bound")
    dates = (now,scheduled_end) + ((next_session_start,) if next_session_start else ())
    if any(d.tzinfo is None or d.utcoffset() is None for d in dates):
        raise ValueError("Aware timestamps required")
    if not enabled or manual_finished or blocked or activity != Activity.OCCUPIED:
        return scheduled_end
    cap = scheduled_end + timedelta(minutes=max_extension_minutes)
    if next_session_start is not None:
        cap = min(cap,next_session_start)
    if now >= cap or now < scheduled_end:
        return scheduled_end
    return max(scheduled_end,min(cap,now+timedelta(minutes=5)))
