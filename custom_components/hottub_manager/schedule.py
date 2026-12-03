"""Pure weekly scheduling and occurrence expansion."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo

@dataclass(frozen=True)
class Slot:
    day: int
    index: int
    enabled: bool
    start: time
    end: time
    target: float
    end_day_offset: int = 0

    @property
    def duration(self):
        base = date(2000, 1, 1)
        return datetime.combine(base + timedelta(days=self.end_day_offset), self.end) - datetime.combine(base, self.start)

@dataclass(frozen=True)
class Occurrence:
    id: str
    start: datetime
    end: datetime
    target: float

def default_week(target):
    enabled = ((True, True), (True, False), (True, True),
               (True, False), (False, True), (True, False), (False, True))
    return tuple(Slot(d, i, enabled[d][i],
                      time(19 if i else (10 if d == 5 else 6)),
                      time(19 if i else (10 if d == 5 else 6), 30), target)
                 for d in range(7) for i in range(2))

def validate_week(slots, minimum, maximum):
    if len(slots) != 14 or {(s.day,s.index) for s in slots} != {(d,i) for d in range(7) for i in range(2)}:
        raise ValueError("Exactly two distinct slots per weekday required")
    intervals = []
    for s in slots:
        if type(s.enabled) is not bool or type(s.end_day_offset) is not int or s.end_day_offset not in (0, 1) or s.start.tzinfo or s.end.tzinfo:
            raise ValueError("Invalid slot")
        if not isfinite(s.target) or not minimum <= s.target <= min(40, maximum):
            raise ValueError("Unsupported target")
        if not timedelta(minutes=5) <= s.duration <= timedelta(hours=6):
            raise ValueError("Invalid duration")
        if s.enabled:
            start = s.day * 86400 + s.start.hour * 3600 + s.start.minute * 60 + s.start.second + s.start.microsecond / 1e6
            intervals.append((start, start+s.duration.total_seconds()))
    intervals.sort()
    for a,b in zip(intervals, intervals[1:]):
        if a[1] > b[0]:
            raise ValueError("Overlapping sessions")
    if intervals and intervals[-1][1] > intervals[0][0]+7*86400:
        raise ValueError("Overlapping Sunday/Monday sessions")

def materialize(slots, first_day, days, timezone_name, cancelled=()):
    if not 1 <= days <= 14:
        raise ValueError("Invalid horizon")
    zone = ZoneInfo(timezone_name)
    result = []
    for offset in range(days):
        day = first_day + timedelta(days=offset)
        for s in slots:
            key = f"{day.isoformat()}:{s.day}:{s.index}"
            if s.day != day.weekday() or not s.enabled or key in cancelled:
                continue
            start = datetime.combine(day, s.start).replace(tzinfo=zone, fold=0).astimezone(timezone.utc)
            result.append(Occurrence(key, start, start+s.duration, s.target))
    result.sort(key=lambda o: o.start)
    if any(a.end > b.start for a,b in zip(result,result[1:])):
        raise ValueError("Overlapping resolved occurrences")
    return result
