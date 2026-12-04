"""Advisory occupancy tracker with sustained evidence and bounded extensions."""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Advice:
    status: str
    duration_minutes: float|None=None
    extension_until: float|None=None
    lid_warning: bool=False

class UsageTracker:
    def __init__(self):
        self.last=None
        self.positive_since=None
        self.absent_since=None
        self.open_since=None
        self.started=None
        self.session_id=None

    def update(self,now,signals,booking=None,*,blocked=False,paused=False):
        if not isfinite(now):
            raise ValueError("Invalid timestamp")
        if self.last is not None and not 0<now-self.last<=90:
            self.positive_since=self.absent_since=self.open_since=self.started=None
            self.session_id=None
        self.last=now
        if signals.people is True:
            if self.positive_since is None: self.positive_since=now
            self.absent_since=None
            self.open_since=None
            if self.started is None and now-self.positive_since>=60:
                self.started=self.positive_since
                self.session_id=booking.id if booking else None
        else:
            self.positive_since=None
            if signals.people is False:
                if self.absent_since is None: self.absent_since=now
                if signals.lid in ("open","half_open") and signals.jets is False:
                    if self.open_since is None: self.open_since=now
                else: self.open_since=None
            else:
                self.absent_since=self.open_since=None
        warning=self.open_since is not None and now-self.open_since>=900 and self.started is not None
        if self.started is None:
            return Advice("waiting_for_confirmed_use")
        duration=round((now-self.started)/60,1)
        if self.absent_since is not None and now-self.absent_since>=180 and signals.lid=="closed" and signals.jets is False:
            same=booking is not None and self.session_id==booking.id and booking.start<=now<booking.end
            self.started=self.session_id=None
            return Advice("suggest_early_finish" if same and not paused and not blocked else "observed_finish",duration)
        extension=None
        if (booking is not None and self.session_id==booking.id and signals.people is True
                and not paused and not blocked and booking.end<=now<booking.end+1800):
            extension=min(now+300,booking.end+1800)
        return Advice("suggest_extension" if extension is not None else "observed_use",duration,extension,warning)
