"""Read an explicitly normalized, locally mapped event feed.

The feed must state confirmation and a source-generated validity deadline.
Never infer free power from event names or a generic EV dispatch.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from .tariff_windows import Event, aware
from .grid_inputs import rate

@dataclass(frozen=True)
class Feed:
    events: tuple=()
    status: str="not_configured"

def parse_time(value):
    if isinstance(value,str):
        value=datetime.fromisoformat(value.replace("Z","+00:00"))
    if not aware(value):
        raise ValueError("Aware timestamp required")
    return value.astimezone(timezone.utc)

def read_events(states,options,now):
    entity=options.get("event_feed_entity")
    if not entity:
        return Feed()
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return Feed(status="unavailable")
    try:
        now=parse_time(now)
        attrs=state.attributes
        updated=parse_time(attrs["source_updated_at"])
        valid_until=parse_time(attrs["valid_until"])
        if not updated<=now<valid_until or now-updated>timedelta(hours=6) or valid_until-updated>timedelta(hours=24):
            return Feed(status="stale")
        rows=attrs["events"]
        if not isinstance(rows,list) or len(rows)>100:
            raise ValueError("Invalid event list")
        result=[]
        for row in rows:
            if not isinstance(row,dict) or type(row.get("confirmed")) is not bool:
                raise ValueError("Missing confirmation")
            if not row["confirmed"]: continue
            start,end=parse_time(row["start"]),parse_time(row["end"])
            kind=row["kind"]
            if not start<end or end-start>timedelta(days=2):
                raise ValueError("Invalid interval")
            if end<=now: continue
            if start>now+timedelta(days=2): continue
            price=None
            if kind in ("up","discount"):
                if row.get("currency")!=options.get("currency","GBP"):
                    raise ValueError("Mismatched currency")
                price=rate(row.get("price"))
                if price is None:
                    raise ValueError("Explicit price required")
            result.append(Event(start,end,kind,True,price))
        return Feed(tuple(result),"fresh")
    except (ValueError,TypeError,KeyError,OverflowError):
        return Feed(status="invalid")

def active_down(feed,now):
    return any(e.kind=="down" and e.start.timestamp()<=now.timestamp()<e.end.timestamp() for e in feed.events)
