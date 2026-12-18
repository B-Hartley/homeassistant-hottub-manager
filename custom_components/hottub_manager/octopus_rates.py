"""Read-only adapter for Octopus Energy public day-rate events (GBP/kWh)."""
from dataclasses import dataclass
from datetime import datetime,timezone,timedelta,time
from zoneinfo import ZoneInfo
from .grid_inputs import rate

@dataclass(frozen=True)
class Rate:
    start: datetime
    end: datetime
    price: float
    projected: bool=False

def stamp(value):
    if isinstance(value,str):
        value=datetime.fromisoformat(value.replace("Z","+00:00"))
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Aware rate timestamp required")
    return value.astimezone(timezone.utc)

def read_octopus(states,options,now):
    keys=("octopus_current_rate","octopus_today_rates","octopus_tomorrow_rates")
    if not any(options.get(k) for k in keys):
        return (), "not_configured"
    try:
        if options.get("currency","GBP")!="GBP" or not all(options.get(k) for k in keys):
            raise ValueError("Incomplete import tariff configuration")
        current=states.get(options[keys[0]])
        if current is None or current.state in ("unknown","unavailable"):
            raise ValueError("Current rate unavailable")
        attrs=current.attributes
        if attrs.get("is_export") is not False or attrs.get("unit_of_measurement") not in ("GBP/kWh","£/kWh"):
            raise ValueError("Import GBP rate required")
        identity=tuple(attrs.get(k) for k in ("mpan","serial_number"))
        if not all(identity):
            raise ValueError("Missing meter identity")
        now=stamp(now)
        rows={}
        for key in keys[1:]:
            entity=states.get(options[key])
            if entity is None or entity.state in ("unknown","unavailable"):
                continue
            a=entity.attributes
            if tuple(a.get(k) for k in ("mpan","serial_number"))!=identity:
                raise ValueError("Meter mismatch")
            if a.get("is_export") is True or a.get("tariff_code")!=attrs.get("tariff"):
                raise ValueError("Tariff mismatch")
            published=stamp(entity.state)
            # Day events fire only when rates change, not as heartbeats.
            if not timedelta(0)<=now-published<=timedelta(hours=48):
                continue
            raw=a.get("rates")
            if not isinstance(raw,(list,tuple)) or len(raw)>100:
                raise ValueError("Invalid rate rows")
            for row in raw:
                start,end=stamp(row["start"]),stamp(row["end"])
                price=rate(row["value_inc_vat"])
                if price is None or not timedelta(0)<end-start<=timedelta(hours=1):
                    raise ValueError("Invalid rate interval")
                r=Rate(start,end,price)
                if start in rows and rows[start]!=r:
                    raise ValueError("Conflicting rates")
                rows[start]=r
        ordered=tuple(sorted(rows.values(),key=lambda r:r.start))
        if any(a.end>b.start for a,b in zip(ordered,ordered[1:])):
            raise ValueError("Overlapping rates")
        actual=next((r for r in ordered if r.start<=now<r.end),None)
        if actual is None or rate(current.state) is None or abs(actual.price-rate(current.state))>0.00001:
            raise ValueError("Current price mismatch")
        return ordered,"native"
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return (), "native_unavailable"

def price_at(rates,when):
    return next((r.price for r in rates if r.start<=when<r.end),None)

def repeating_rates(states,options,now,zone):
    """Derive ordinary two-rate prices from an explicitly selected import event.
    
    Require a complete local day, including DST days. Never repeat dispatches.
    The selected entity must be the native Octopus import day-rate event.
    """
    try:
        if options.get("currency","GBP")!="GBP":
            raise ValueError("GBP required")
        entity_id=options.get("octopus_today_rates","")
        if not entity_id.startswith("event.octopus_energy_electricity_") or not entity_id.endswith("_current_day_rates") or "_export_" in entity_id:
            raise ValueError("Select Octopus import current day rates")
        state=states.get(entity_id)
        if state is None:
            raise ValueError("Missing event")
        a=state.attributes
        if a.get("event_type")!="octopus_energy_electricity_current_day_rates" or a.get("is_export") is True:
            raise ValueError("Unexpected event")
        if not all(a.get(k) for k in ("mpan","serial_number","tariff_code")):
            raise ValueError("Missing meter or tariff identity")
        now=stamp(now)
        if not timedelta(0)<=now-stamp(state.state)<=timedelta(hours=48):
            raise ValueError("Stale event")
        tz=ZoneInfo(zone)
        day=now.astimezone(tz).date()
        begin=datetime.combine(day,time.min,tzinfo=tz).astimezone(timezone.utc)
        end=datetime.combine(day+timedelta(days=1),time.min,tzinfo=tz).astimezone(timezone.utc)
        raw=a["rates"]
        if not isinstance(raw,(list,tuple)) or not 46<=len(raw)<=50:
            raise ValueError("Incomplete day")
        rows=[]
        normal=[set(),set()]
        for row in raw:
            start,finish=stamp(row["start"]),stamp(row["end"])
            price=rate(row["value_inc_vat"])
            if price is None or finish-start!=timedelta(minutes=30):
                raise ValueError("Invalid interval")
            rows.append(Rate(start,finish,price))
            local=start.astimezone(tz).time()
            if row.get("is_intelligent_adjusted") is not True:
                normal[0 if local<time(5,30) or local>=time(23,30) else 1].add(price)
        rows.sort(key=lambda r:r.start)
        if rows[0].start!=begin or rows[-1].end!=end or any(x.end!=y.start for x,y in zip(rows,rows[1:])):
            raise ValueError("Incomplete or overlapping day")
        if any(len(group)!=1 for group in normal):
            raise ValueError("Not a stable two-rate tariff")
        cheap,standard=(next(iter(group)) for group in normal)
        if cheap>=standard:
            raise ValueError("Unexpected overnight price")
        # Only ordinary prices repeat. Use UTC steps to preserve DST folds.
        next_end=datetime.combine(day+timedelta(days=2),time.min,tzinfo=tz).astimezone(timezone.utc)
        cursor=end
        while cursor<next_end:
            local=cursor.astimezone(tz).time()
            price=cheap if local<time(5,30) or local>=time(23,30) else standard
            rows.append(Rate(cursor,cursor+timedelta(minutes=30),price,True))
            cursor+=timedelta(minutes=30)
        return tuple(rows),"native_repeating_projected",cheap,standard
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return (),"native_unavailable",None,None


def repeating_window_fallback(states, options, now):
    """Allow clock timing for a missing day event, never a conflicting tariff."""
    entity = options.get("octopus_today_rates")
    if (options.get("octopus_repeating") is not True
            or not isinstance(entity, str)
            or not entity.startswith("event.octopus_energy_electricity_")
            or not entity.endswith("_current_day_rates") or "_export_" in entity
            or options.get("currency", "GBP") != "GBP"):
        return False
    event = states.get(entity)
    if event is None or event.state in ("unknown", "unavailable"):
        return True
    # During the midnight rollover yesterday's rates can remain on the
    # entity briefly. Current/future rows rejected by the parser must not
    # be reinterpreted as a cheap period.
    try:
        rows = event.attributes.get("rates", ())
        return (event.attributes.get("is_export") is not True
                and isinstance(rows, (tuple, list))
                and all(stamp(row["end"]) <= stamp(now) for row in rows))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
