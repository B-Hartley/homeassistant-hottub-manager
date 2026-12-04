"""Read-only adapter for Octopus Energy public day-rate events (GBP/kWh)."""
from dataclasses import dataclass
from datetime import datetime,timezone,timedelta
from .grid_inputs import rate

@dataclass(frozen=True)
class Rate:
    start: datetime
    end: datetime
    price: float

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
