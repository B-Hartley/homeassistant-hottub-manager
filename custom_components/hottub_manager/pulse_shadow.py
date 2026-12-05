"""Non-actuating scheduled pulse rehearsal with no persisted booking mutations."""
from .gestures import scheduled_pulse

class PulseShadow:
    def __init__(self):
        self.seen=None
        self.last=None
        self.running=None

    def update(self,now,booking,*,eligible,active,paused):
        stamp=now.timestamp()
        continuous=self.last is not None and 0<stamp-self.last<=90
        self.last=stamp
        if booking is None:
            self.running=None
            self.seen=None
            return False
        key=(booking.id,booking.start.timestamp(),booking.end.timestamp(),booking.target)
        start=key[1]
        if self.running is not None and (not continuous or self.running!=key or eligible is not True or active or paused or stamp>=start):
            self.running=None
        if self.running==key:
            self.seen=(key,stamp)
            return True
        # Require a continuous observation before the two-minute window.
        # Starting/reloading inside the window cannot initiate a pulse.
        previous=self.seen
        self.seen=(key,stamp)
        if not continuous or previous is None or previous[0]!=key or previous[1]>=start-120:
            return False
        if not scheduled_pulse(stamp,start,key[2],blocked=eligible is not True or active,
                               paused=paused,commissioned=True):
            return False
        self.running=key
        return True
