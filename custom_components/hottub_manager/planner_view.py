"""Pure dated planner presentation, preserving disabled and cancelled slots."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from .session_bridge import occurrences
from .schedule_settings import expand
from .schedule import Occurrence

def snapshot(settings,state,now,zone,minimum,maximum):
    tz=ZoneInfo(zone)
    first=now.astimezone(tz).date()
    # Match the observer's complete bounded booking horizon.
    recurring=expand(settings,first-timedelta(days=1),14,zone,minimum,maximum)
    recurring+=expand(settings,first+timedelta(days=13),3,zone,minimum,maximum)
    effective=occurrences(state,recurring,now)
    restorable=dict(state.restorable)
    cancelled_candidates={o.id:o for o in recurring}
    for b in state.bookings:
        cancelled_candidates[b.id]=Occurrence(b.id,datetime.fromtimestamp(b.start,timezone.utc),
            datetime.fromtimestamp(b.end,timezone.utc),b.target)
    can_restore=lambda o: (o is not None and o.id in state.cancelled and o.start>now
                           and restorable.get(o.id)==o.start.timestamp())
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
    usual_by_id={o.id:o for o in recurring}
    def moved(o):
        usual=usual_by_id.get(o.id) if o is not None else None
        return usual is not None and usual.start!=o.start
    next_session=describe(upcoming)
    if next_session is not None:
        next_session.update(movable=not state.paused and upcoming.id not in (state.pulse_id,state.boost_id)
                            and upcoming.id not in state.scheduled_pulse_consumed,
                            rescheduled=moved(upcoming),
                            duration_minutes=round((upcoming.end-upcoming.start).total_seconds()/60))
    def extras_for(day):
        rows=[{**describe(o),"cancelled":False,"cancellable":o.start>now,
               "editable":o.start>now and o.id not in (state.pulse_id,state.boost_id)
                   and o.id not in state.scheduled_pulse_consumed,
               "duration_minutes":round((o.end-o.start).total_seconds()/60)}
              for o in effective if o.id.startswith(("once:","telegram:")) and o.start.astimezone(tz).date()==day]
        rows.extend({**describe(o),"cancelled":True,"editable":False,"can_restore":True}
                    for o in cancelled_candidates.values()
                    if o.id.startswith(("once:","telegram:")) and o.start.astimezone(tz).date()==day
                    and can_restore(o))
        return sorted(rows,key=lambda row:(row["start"],row["id"]))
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
                       can_restore=can_restore(cancelled_candidates.get(ident)),
                       rescheduled=moved(actual),
                       effective_start=actual.start.astimezone(tz).isoformat() if actual else None,
                       effective_end=actual.end.astimezone(tz).isoformat() if actual else None)
            rows.append(row)
        extras=extras_for(day)
        days.append({"date":date_key,"slots":rows,"extra":extras})
    later=[row for offset in range(7,16) for row in extras_for(first+timedelta(days=offset))]
    return {"days":days,"later_bookings":later,"week":settings["week"],"session_revision":state.revision,
            "paused":state.paused,"timezone":zone,
            "active_session":describe(active),"next_session":next_session}
