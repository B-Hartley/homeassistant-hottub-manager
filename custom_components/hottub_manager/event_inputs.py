"""Read an explicitly normalized, locally mapped event feed.

The feed must state confirmation and a source-generated validity deadline.
Never infer free power from event names or a generic EV dispatch.
"""
from dataclasses import dataclass, replace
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

def read_normalized(states,options,now):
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
    return any(e.confirmed and e.kind=="down" and e.start.timestamp()<=now.timestamp()<e.end.timestamp() for e in feed.events)

def control_events(events, lead_minutes=5):
    """Advance confirmed Power Down boundaries for advisory control only.

    Preserve the original feed for reporting. Zero disables the margin.
    UTC arithmetic avoids daylight-saving wall-clock ambiguity.
    """
    if type(lead_minutes) is not int or not 0<=lead_minutes<=60:
        raise ValueError("Invalid Power Down lead time")
    return tuple(replace(e,start=e.start.astimezone(timezone.utc)-timedelta(minutes=lead_minutes))
                 if e.confirmed and e.kind=="down" else e for e in events)

def read_octoplus(states,options,now):
    """Only joined sessions count; free electricity is not assumed."""
    result=[]
    account=None
    try:
        now=parse_time(now)
        for kind,field,event_type,list_key in (
            ("down","octopus_power_down_events","octopus_energy_all_octoplus_power_down_sessions","joined_events"),
            ("up","octopus_power_up_events","octopus_energy_all_octoplus_power_up_sessions","events")):
            entity=options.get(field)
            if not entity: continue
            state=states.get(entity)
            if state is None or state.state in ("unknown","unavailable"):
                return Feed(status="unavailable")
            age=now-parse_time(state.state)
            if not timedelta(0)<=age<=timedelta(minutes=60):
                return Feed(status="stale")
            attrs=state.attributes
            identity=attrs.get("account_id")
            if attrs.get("event_type")!=event_type or not identity or (account is not None and identity!=account):
                raise ValueError("Unexpected Octoplus account or event")
            account=identity
            rows=attrs[list_key]
            if not isinstance(rows,(list,tuple)) or len(rows)>500:
                raise ValueError("Invalid joined event list")
            seen=set()
            for row in rows:
                start,end=parse_time(row["start"]),parse_time(row["end"])
                if not start<end or end-start>timedelta(days=2):
                    raise ValueError("Invalid joined event")
                if end<=now or start>now+timedelta(days=2): continue
                key=(start,end,kind)
                if key in seen: continue
                seen.add(key)
                # Joined Power Up can be baseline-based or credited later.
                # Do not model marginal price as zero without explicit evidence.
                result.append(Event(start,end,kind,True,None))
        return Feed(tuple(result),"fresh" if account is not None else "not_configured")
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return Feed(status="invalid")

def read_events(states,options,now):
    normalized=read_normalized(states,options,now)
    native=read_octoplus(states,options,now)
    for feed in (normalized,native):
        if feed.status not in ("fresh","not_configured"):
            return Feed(normalized.events+native.events,feed.status)
    events=tuple(dict.fromkeys(normalized.events+native.events))
    return Feed(events,"fresh" if "fresh" in (normalized.status,native.status) else "not_configured")
