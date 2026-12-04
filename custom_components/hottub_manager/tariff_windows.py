"""Local-time tariff eligibility and confirmed event overlay."""
from dataclasses import dataclass
from datetime import datetime,time,timedelta,timezone
from math import isfinite

def aware(t):
    return isinstance(t,datetime) and t.tzinfo is not None and t.utcoffset() is not None

@dataclass(frozen=True)
class Event:
    start: datetime
    end: datetime
    kind: str
    confirmed: bool=False
    price: float|None=None

    def __post_init__(self):
        if not aware(self.start) or not aware(self.end) or self.end.timestamp()<=self.start.timestamp() or self.kind not in ("down","up","discount"):
            raise ValueError("Invalid event")
        if self.price is not None and (not isfinite(self.price) or self.price<0):
            raise ValueError("Invalid price")

@dataclass(frozen=True)
class Tariff:
    price: float
    allowed: bool
    overnight: bool
    preheat_eligible: bool
    reason: str

def tariff_at(local, cheap, standard, booking_dates, events=(), active_session=False,
              cheap_start=time(23,30), cheap_end=time(5,30)):
    """booking_dates contains local dates of enabled, uncancelled sessions.
    Caller supplies fresh prices and confirmed events; down overrides discounts.
    Eligibility concerns extra comfort preheat, not native protection.
    """
    if not aware(local) or not all(isfinite(v) and v>=0 for v in (cheap,standard)) or cheap_start<=cheap_end:
        raise ValueError("Invalid tariff configuration")
    clock=local.time()
    overnight=clock>=cheap_start or clock<cheap_end
    ending_date=local.date()+timedelta(days=1) if clock>=cheap_start else local.date()
    eligible=bool(active_session or not overnight or ending_date in booking_dates)
    price=cheap if overnight else standard
    now=local.timestamp()
    current=[e for e in events if e.confirmed and e.start.timestamp()<=now<e.end.timestamp()]
    if any(e.kind=="down" for e in current):
        return Tariff(price,False,overnight,False,"confirmed_power_down")
    discounts=[e.price for e in current if e.kind in ("up","discount") and e.price is not None]
    if discounts:
        price=min([price]+discounts)
    return Tariff(price,True,overnight,eligible,"no_booking" if not eligible else "tariff_available")
