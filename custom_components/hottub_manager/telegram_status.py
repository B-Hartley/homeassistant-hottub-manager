"""Plain-text status from verified observer telemetry and current planner state."""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo
from .session_state import effective

def status(state,recurring,now,zone,data,*,available=False):
    if now.utcoffset() is None:
        raise ValueError("Aware clock required")
    stamp=now.timestamp()
    tz=ZoneInfo(zone)
    observed=data.get("observed_at")
    fresh=(available is True and isinstance(observed,datetime) and observed.utcoffset() is not None
           and 0<=stamp-observed.timestamp()<=90)
    water=data.get("water") if fresh else None
    water_text=f"{water:.1f}°C" if type(water) in (int,float) and isfinite(water) and 0<=water<=50 else "unavailable"
    lines=["Hot Tub Manager — planner status (not proof of physical control)",f"Reported water: {water_text}"]
    if water_text!="unavailable" and data.get("spa_water_report_may_be_held") is True:
        lines.append("Water report may be retained; current temperature unverified.")
    if state.paused:
        lines.append("Schedule paused")
        return "\n".join(lines)
    sessions=effective(state,recurring,stamp)
    if not sessions:
        lines.append("No upcoming booking")
        return "\n".join(lines)
    b=sessions[0]
    local=datetime.fromtimestamp(b.start,tz)
    lines.append(("Active session" if b.start<=stamp else "Next session")+f": {local:%a %d %b %H:%M}, {b.target:g}°C")
    ready=data.get("estimated_ready")
    # Forecast is relevant only for the same booking and revision.
    if (fresh and data.get("session_revision")==state.revision
            and isinstance(data.get("next_session"),datetime)
            and data["next_session"].utcoffset() is not None
            and abs(data["next_session"].timestamp()-b.start)<1
            and data.get("next_target")==b.target and isinstance(ready,datetime) and ready.utcoffset() is not None):
        lines.append(f"Estimated ready: {ready.astimezone(tz):%a %H:%M}")
    else:
        lines.append("Readiness estimate unavailable")
    return "\n".join(lines)
