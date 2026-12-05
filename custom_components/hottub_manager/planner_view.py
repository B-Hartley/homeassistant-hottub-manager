"""Pure dated planner presentation, preserving disabled and cancelled slots."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from .session_bridge import occurrences
from .schedule_settings import expand

def snapshot(settings,state,now,zone,minimum,maximum):
    tz=ZoneInfo(zone)
    first=now.astimezone(tz).date()
    recurring=expand(settings,first-timedelta(days=1),9,zone,minimum,maximum)
    effective=occurrences(state,recurring,now)
    # Include sessions that began yesterday. The card must not infer current
    # actions from just the rows displayed for today's date.
    def describe(occurrence):
        if occurrence is None:
            return None
        return {"id":occurrence.id,"start":occurrence.start.astimezone(tz).isoformat(),
                "end":occurrence.end.astimezone(tz).isoformat(),"target":occurrence.target}
    active=next((o for o in effective if o.start<=now<o.end),None)
    upcoming=next((o for o in effective if o.start>now),None)
    by_id={o.id:o for o in effective}
    days=[]
    for offset in range(7):
        day=first+timedelta(days=offset)
        date_key=day.isoformat()
        patches=settings["overrides"].get(date_key,{})
        rows=[]
        for original in sorted(settings["week"],key=lambda r:r["index"]):
            if original["day"]!=day.weekday(): continue
            row=dict(original,**patches.get(str(original["index"]),{}))
            ident=f'{date_key}:{row["day"]}:{row["index"]}'
            actual=by_id.get(ident)
            row.update(id=ident,overridden=str(row["index"]) in patches,
                       cancelled=ident in state.cancelled,
                       effective_start=actual.start.astimezone(tz).isoformat() if actual else None,
                       effective_end=actual.end.astimezone(tz).isoformat() if actual else None)
            rows.append(row)
        extras=[{"id":o.id,"start":o.start.astimezone(tz).isoformat(),
                 "end":o.end.astimezone(tz).isoformat(),"target":o.target}
                for o in effective if o.id.startswith(("once:","telegram:")) and o.start.astimezone(tz).date()==day]
        days.append({"date":date_key,"slots":rows,"extra":extras})
    return {"days":days,"week":settings["week"],"session_revision":state.revision,
            "paused":state.paused,"timezone":zone,
            "active_session":describe(active),"next_session":describe(upcoming)}
