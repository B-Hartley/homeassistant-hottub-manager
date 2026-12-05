"""Pure ancillary lighting intents. No device service calls."""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Flash:
    count: int
    seconds: float = 1.0

def acknowledgement(action, *, accepted, light_off, occupied):
    """Do not interrupt an illuminated or occupied spa."""
    if accepted is not True or light_off is not True or occupied is not False:
        return None
    if action=="use_now":
        return Flash(1)
    if action in ("end","gesture_finish","auto_finish"):
        return Flash(2)
    return None

@dataclass(frozen=True)
class PatioLease:
    started: float
    expires: float
    ownership: str

class PatioIntent:
    """Five minute light lease; relinquish on manual changes or unknown state."""
    def __init__(self):
        self.lease=None
        self.last_finish=None

    def finish(self,now,finish_id,*,confirmed,dark,light_off,enabled,ownership):
        if not isfinite(now) or not isinstance(finish_id,str) or not finish_id:
            return None
        if finish_id==self.last_finish:
            return None
        self.last_finish=finish_id
        if self.lease is not None or not all(v is True for v in (confirmed,dark,light_off,enabled)):
            return None
        if not isinstance(ownership,str) or not ownership:
            return None
        self.lease=PatioLease(now,now+300,ownership)
        return "turn_on"

    def tick(self,now,*,light_on,ownership,enabled):
        lease=self.lease
        if lease is None:
            return None
        if not isfinite(now) or now<lease.started or enabled is not True or light_on is not True or ownership!=lease.ownership:
            self.lease=None
            return None
        if now>=lease.expires:
            self.lease=None
            return "turn_off"
        return None
