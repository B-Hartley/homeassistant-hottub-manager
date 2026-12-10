"""Observer-only temperature objectives; native thermostat owns heater cycles.

An ideal-duty forecast supplies timing and storage estimates, not heater commands.
A committed objective survives ordinary replanning until its deadline, provided
the booking, tariff and safety evidence remain valid. No device writes.
"""
from datetime import datetime
from math import isfinite,ceil

def temperature(value):
    return type(value) in (int,float) and isfinite(value) and 28<=value<=40

def instant(value):
    if isinstance(value,str):
        value=datetime.fromisoformat(value)
    if not isinstance(value,datetime) or value.utcoffset() is None:
        raise ValueError("Aware timestamp required")
    return value.timestamp()

class EconomicBlocks:
    def __init__(self):
        self.block=None
        self.last=None
        self.reason=None
        self.deadline=None

    def reset(self):
        self.block=self.last=self.reason=self.deadline=None

    def update(self,now,advice,water,booking_id,session_target,*,eligible,
               session_start=None,events=()):
        if eligible is not True or advice.get("status")!="advisory" or not booking_id or not all(
                temperature(v) for v in (water,session_target)) or abs(session_target*2-round(session_target*2))>1e-8:
            self.reset()
            return None
        try:
            stamp=instant(now)
            if self.last is not None and not 0<stamp-self.last<=90:
                self.reset()
            self.last=stamp
            rows=advice["timeline"]
            if not 1<=len(rows)<=576:
                raise ValueError("Invalid forecast length")
            booking_deadline=instant(session_start) if session_start is not None else instant(rows[-1]["end"])
            if booking_deadline<=stamp:
                raise ValueError("Expired booking")
            down_events=tuple(sorted((instant(e.start),instant(e.end)) for e in events
                        if e.confirmed and e.kind=="down" and instant(e.end)>stamp
                        and instant(e.start)<=booking_deadline))
            if any(a<=stamp<b for a,b in down_events):
                raise ValueError("Active Power Down")
            down=down_events[0][0] if down_events else None
            first=rows[0]
            price=first["price"]
            if type(price) not in (int,float) or not isfinite(price) or price<0 or first["allowed"] is not True:
                raise ValueError("Invalid first interval")
            # Only contiguous, allowed intervals at this price form a phase.
            # Price changes, a Power Down, and the booking are hard boundaries.
            limit=min(booking_deadline,down if down is not None else booking_deadline)
            phase_end=stamp
            endpoint=None
            next_price=None
            for row in rows:
                a,b=instant(row["start"]),instant(row["end"])
                if (a>phase_end+1e-6 or b<=phase_end or b-a>900.01
                        or (phase_end>stamp and abs(a-phase_end)>1e-6)):
                    raise ValueError("Invalid forecast continuity")
                if row["allowed"] is not True or row["price"]!=price:
                    next_price=row["price"] if row["allowed"] is True else None
                    break
                if b>limit+1e-6:
                    raise ValueError("Missing objective boundary")
                phase_end=b
                endpoint=row.get("temperature")
                if b>=limit-1e-6:
                    break
            if phase_end<=stamp:
                raise ValueError("Empty objective phase")
            minutes=first["heating_minutes"]
            first_end=instant(first["end"])
            if type(minutes) not in (int,float) or not isfinite(minutes) or not 0<=minutes<=(first_end-stamp)/60+.02:
                raise ValueError("Invalid heating duration")
            if advice.get("method")=="thermostat":
                target=first.get("setpoint")
                if not temperature(target) or abs(target*2-round(target*2))>1e-8 or target!=advice.get("target"):
                    raise ValueError("Invalid thermostat forecast")
                due=stamp if target>28 else first_end
                wants_heat=target>28
            else:
                due=first_end-minutes*60
                wants_heat=minutes>0
            reason="session_target"
            target=session_target
            if down is not None and abs(phase_end-down)<1e-6:
                reason="power_down_preparation"
                if not temperature(endpoint):
                    raise ValueError("Missing Power Down temperature")
                target=min(40,ceil(endpoint*2-1e-8)/2)
            elif (phase_end<booking_deadline and type(next_price) in (int,float)
                    and isfinite(next_price) and next_price>price):
                reason="stored_heat"
                if not temperature(endpoint):
                    raise ValueError("Missing storage temperature")
                target=min(40,ceil(endpoint*2-1e-8)/2)
            # For a sustained thermostat forecast, the simulated setpoint is
            # the objective, not the predicted water temperature rounded up.
            # Ordinary heating still uses the actual booked target.
            if advice.get("method")=="thermostat" and reason!="session_target" and wants_heat:
                target=first["setpoint"]
            key=(booking_id,booking_deadline,session_target,phase_end,price,down_events,reason,advice.get("method"))
            if self.block is not None and self.block[0]==key and stamp<phase_end:
                # Once heating begins, maintain the objective, including after
                # reaching it; only native thermostat regulates heater demand.
                _,old_due,old_target,started=self.block
                if not started and wants_heat:
                    # A colder reading can require heat sooner. Never postpone
                    # the existing commitment, but accept a newly earlier
                    # deadline and its associated objective before starting.
                    if due<old_due:
                        old_due,old_target=due,target
                if started or stamp>=old_due:
                    self.block=(key,old_due,old_target,True)
                    self.reason,self.deadline=reason,phase_end
                    return old_target
                self.block=(key,old_due,old_target,False)
                return None
            self.block=None
            self.reason=self.deadline=None
            if wants_heat:
                started=stamp>=due
                self.block=(key,due,target,started)
                if started:
                    self.reason,self.deadline=reason,phase_end
                    return target
            return None
        except (KeyError,IndexError,TypeError,ValueError,OverflowError):
            self.reset()
            return None
