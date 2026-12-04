"""Pure conversion between planner occurrences and persisted commands."""
from datetime import datetime, timezone
from .schedule import Occurrence
from .session_state import Booking,effective

def bookings(occurrences):
    return tuple(Booking(s.id,s.start.timestamp(),s.end.timestamp(),s.target) for s in occurrences)

def occurrences(state,recurring,now):
    return tuple(Occurrence(b.id,datetime.fromtimestamp(b.start,timezone.utc),
                 datetime.fromtimestamp(b.end,timezone.utc),b.target)
                 for b in effective(state,bookings(recurring),now.timestamp()))
