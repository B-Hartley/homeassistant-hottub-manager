"""Advisory occupancy tracker with sustained evidence and bounded extensions."""
from dataclasses import dataclass,replace
from math import isfinite
from .usage_history import Usage
from .activity import observed_profile
from .door_lid_usage import CLOSED_CONFIRM

@dataclass(frozen=True)
class Advice:
    status: str
    duration_minutes: float|None=None
    extension_until: float|None=None
    lid_warning: bool=False
    completed: Usage|None=None

class UsageTracker:
    def __init__(self):
        self.last=None
        self.positive_since=None
        self.absent_since=None
        self.open_since=None
        self.started=None
        self.session_id=None
        self.original_end=None
        self.profile_counts={}
        self.confirmed=False

    def update(self,now,signals,booking=None,*,blocked=False,paused=False,next_start=None,inference=None):
        if not isfinite(now):
            raise ValueError("Invalid timestamp")
        if self.last is not None and not 0<now-self.last<=90:
            self.positive_since=self.absent_since=self.open_since=self.started=None
            self.session_id=None
            self.original_end=None
            self.profile_counts={}
            self.confirmed=False
        self.last=now
        if inference is not None:
            return self._update_inferred(now,signals,booking,inference,blocked,paused,next_start)
        if signals.people is True:
            if self.positive_since is None: self.positive_since=now
            self.absent_since=None
            self.open_since=None
            if self.started is None and now-self.positive_since>=60:
                self.started=self.positive_since
                self.session_id=booking.id if booking else None
                self.original_end=booking.end if booking else None
                self.profile_counts={}
            if self.started is not None:
                p=observed_profile(signals).value
                self.profile_counts[p]=self.profile_counts.get(p,0)+1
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
            finish=self.absent_since
            profile=max(self.profile_counts,key=self.profile_counts.get) if self.profile_counts else "auto"
            record=Usage(self.started,finish,profile,self.session_id is not None) if 60<=finish-self.started<=86400 else None
            self.started=self.session_id=self.original_end=None
            self.profile_counts={}
            return Advice("suggest_early_finish" if same and not paused and not blocked else "observed_finish",duration,completed=record)
        extension=None
        if (booking is not None and self.session_id==booking.id and signals.people is True
                and not paused and not blocked and self.original_end is not None):
            cap=self.original_end+1800
            if next_start is not None: cap=min(cap,next_start)
            if booking.end<=now<cap:
                extension=min(now+300,cap)
        return Advice("suggest_extension" if extension is not None else "observed_use",duration,extension,warning)

    def _update_inferred(self,now,signals,booking,inference,blocked,paused,next_start):
        active=inference.activity in ("occupied","probable_occupied")
        if active:
            if self.started is None:
                self.started=now
                self.session_id=booking.id if booking else None
                self.original_end=booking.end if booking else None
                self.profile_counts={}
                self.confirmed=False
            self.confirmed=self.confirmed or inference.confidence=="confirmed"
            p=observed_profile(replace(signals,lid=inference.lid)).value
            self.profile_counts[p]=self.profile_counts.get(p,0)+1
        if self.started is None:
            return Advice("waiting_for_door_then_lid")
        duration=round((now-self.started)/60,1)
        if inference.finished:
            same=booking is not None and self.session_id==booking.id and booking.start<=now<booking.end
            finish=max(self.started,now-(inference.closed_seconds or CLOSED_CONFIRM))
            profile=max(self.profile_counts,key=self.profile_counts.get) if self.profile_counts else "auto"
            record=(Usage(self.started,finish,profile,self.session_id is not None,
                          "confirmed" if self.confirmed else "inferred")
                    if 60<=finish-self.started<=86400 else None)
            self.started=self.session_id=self.original_end=None
            self.profile_counts={}
            self.confirmed=False
            return Advice("suggest_early_finish" if same and not paused and not blocked else "observed_finish",duration,completed=record)
        if not active:
            return Advice("usage_uncertain",duration)
        # Advice only. Actual automatic session changes use independently
        # verified atomic source evidence, never this inferred state.
        extension=None
        if (booking is not None and self.session_id==booking.id and not paused
                and not blocked and self.original_end is not None):
            cap=self.original_end+1800
            if next_start is not None: cap=min(cap,next_start)
            if booking.end<=now<cap:
                extension=min(now+300,cap)
        return Advice("suggest_extension" if extension is not None else
                      "observed_use" if inference.confidence=="confirmed" else "probable_use",
                      duration,extension)

