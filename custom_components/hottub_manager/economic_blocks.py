"""Observer-only, fixed-boundary economic heating intent.

Commit a short block rather than chasing a moving fractional start time.
Never extend a block across a tariff/event boundary or retain it after
loss of safety evidence. A thermostat cannot enforce modeled duty exactly.
"""
from datetime import datetime
from math import isfinite,ceil

class EconomicBlocks:
    def __init__(self):
        self.block=None
        self.last=None
        self.boundary_pending=False

    def reset(self):
        self.block=self.last=None
        self.boundary_pending=False

    def update(self,now,advice,water,booking_id,session_target,*,eligible):
        self.boundary_pending=False
        stamp=now.timestamp()
        if eligible is not True or advice.get("status")!="advisory" or not booking_id or not all(
            type(v) in (int,float) and isfinite(v) and 28<=v<=40 for v in (water,session_target)):
            self.reset()
            return None
        if self.last is not None and not 0<stamp-self.last<=90:
            self.reset()
        self.last=stamp
        rows=advice.get("timeline",[])
        try:
            row=rows[0]
            start=datetime.fromisoformat(row["start"])
            end=datetime.fromisoformat(row["end"])
            if start.utcoffset() is None or end.utcoffset() is None or not start<=now<end:
                raise ValueError()
            duration=(end-now).total_seconds()
            minutes=row["heating_minutes"]
            price=row["price"]
            if not all(type(v) in (int,float) and isfinite(v) for v in (minutes,price)) or not 0<=minutes<=duration/60+.02 or price<0 or duration>900 or row["allowed"] is not True:
                raise ValueError()
        except (KeyError,IndexError,TypeError,ValueError,OverflowError):
            self.reset()
            return None
        key=(booking_id,session_target,end.timestamp(),price,advice.get("method","ideal_duty"))
        if advice.get("method")=="thermostat":
            # A physical setpoint plan already models switching behaviour.
            # Do not translate its predicted heating minutes into a late start.
            target=row.get("setpoint")
            if (type(target) not in (int,float) or not isfinite(target)
                    or not 28<=target<=40 or abs(target*2-round(target*2))>1e-8
                    or target!=advice.get("target")):
                self.reset()
                return None
            if self.block is not None and self.block[0]==key:
                return self.block[2]
            if duration<=30:
                self.block=None
                self.boundary_pending=True
                return None
            # Commit the exact simulated setpoint until the interval ends.
            # Replanning cannot oscillate it within that interval. A hard
            # safety/eligibility change above always discards the commitment.
            self.block=(key,stamp,target)
            return target
        # At a boundary, a tiny residual interval is not a useful command
        # window. Withhold the suggestion instead of commanding standby.
        # Caller must distinguish this from an affirmative standby intent.
        if duration<=30 and (self.block is None or self.block[0]!=key):
            self.block=None
            self.boundary_pending=True
            return None
        if self.block is not None and self.block[0]==key:
            # A committed block ends at the original boundary, or earlier if
            # the temperature ceiling is reached. No repeated starts in this block.
            target=self.block[2]
            if target is not None and water>=target:
                self.block=(key,self.block[1],None)
                target=None
            return target if stamp>=self.block[1] else None
        self.block=None
        # Keep a fixed late-start instant, computed once per boundary. Recheck
        # planned permission at every refresh; never inherit an earlier tariff.
        due=end.timestamp()-minutes*60
        if minutes<=0 or water>=40:
            self.block=(key,end.timestamp(),None)
            return None
        target=min(40,max(session_target,ceil((water+.5)*2)/2))
        self.block=(key,due,target)
        return target if stamp>=due else None
