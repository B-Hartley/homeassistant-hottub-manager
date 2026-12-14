"""Advisory door-first usage inference. Never supplies actuator evidence."""
from dataclasses import dataclass

OPEN=frozenset(("open","half_open"))
DOOR_WINDOW=300
OPEN_CONFIRM=20
CLOSED_CONFIRM=180
CLOSED_WITHOUT_EXIT=300
UNKNOWN_GRACE=10
MAX_SAMPLE_GAP=90

@dataclass(frozen=True)
class Inference:
    activity: str
    lid: str|None
    confidence: str
    finished: bool=False
    closed_seconds: float|None=None

class DoorLidUsage:
    """Record real door/lid edges, then confirm them on the observation clock.

    A missed person detection is not proof of absence. A session stays
    latched across short false-closed or unavailable readings. A reboot
    cannot reconstruct an entry from a cached open lid or a closed door.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.door_at=None
        self.raw=None
        self.raw_since=None
        self.open_since=None
        self.entry_candidate=False
        self.filtered=None
        self.close_since=None
        self.last=None
        self.latched=False

    def door_opened(self,now):
        self.door_at=now

    def lid_changed(self,now,lid):
        if lid==self.raw:
            return
        previous=self.raw
        self.raw=lid
        self.raw_since=now
        # A change within the open family does not interrupt the opening.
        if lid in OPEN:
            if previous not in OPEN:
                self.open_since=now
                self.entry_candidate=(previous=="closed"
                    and self.door_at is not None and 0<=now-self.door_at<=DOOR_WINDOW)
        else:
            self.open_since=None
            self.entry_candidate=False
        # A real intervening edge must break continuous closing evidence,
        # even if the observer's next periodic sample misses it.
        self.close_since=None

    def update(self,now,signals):
        if self.last is not None and not 0<=now-self.last<=MAX_SAMPLE_GAP:
            self.reset()
        self.last=now
        self.lid_changed(now,signals.lid)
        if self.raw is None:
            self.close_since=None
            if self.raw_since is None or now-self.raw_since>UNKNOWN_GRACE:
                self.filtered=None
                return Inference("unknown",None,"unknown")
            return Inference("probable_occupied" if self.latched else "unknown",
                             self.filtered,"probable" if self.latched else "unknown")
        if self.raw in OPEN:
            if now-self.raw_since>=OPEN_CONFIRM:
                self.filtered=self.raw
            elif self.filtered not in OPEN:
                self.filtered=None
            if (self.entry_candidate and self.open_since is not None
                    and now-self.open_since>=OPEN_CONFIRM):
                self.latched=True
            if self.latched:
                return Inference("occupied" if signals.people is True else "probable_occupied",
                                 self.filtered,"confirmed" if signals.people is True else "probable")
            return Inference("preparing",self.filtered,"unconfirmed")
        # Closed reports need a much longer confirmation after an entry.
        if not self.latched:
            self.filtered="closed"
            return Inference("idle",self.filtered,"unconfirmed")
        if signals.jets is False and signals.people is not True:
            if self.close_since is None:
                self.close_since=now
            elapsed=now-self.close_since
            exit_seen=(self.door_at is not None and self.raw_since<=self.door_at<=now)
            # A longer false-closed report is known to occur at night. An exit
            # edge corroborates the three-minute timer; otherwise wait five
            # minutes and require no positive underwater light evidence.
            if (elapsed>=CLOSED_CONFIRM and exit_seen
                    or elapsed>=CLOSED_WITHOUT_EXIT and signals.lights is not True):
                self.latched=False
                self.filtered="closed"
                self.door_at=None
                self.close_since=None
                return Inference("possibly_finished","closed","probable",True,elapsed)
            if elapsed>=CLOSED_CONFIRM and not exit_seen:
                return Inference("finish_unconfirmed",None,"unknown")
        else:
            self.close_since=None
        return Inference("probable_occupied",self.filtered,"probable")
