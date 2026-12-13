"""Independent native-thermostat schedule and optional legacy comparison.

The ramp is time-based, not an estimate of measured water temperature.
It delegates heater regulation to the spa's own Ready-mode thermostat.
The legacy sensor is read-only and never contributes to the ramp.
"""
from math import ceil,isfinite
from datetime import timedelta
from zoneinfo import ZoneInfo
from .tariff_windows import aware,tariff_at
from .shadow_control import Shadow,shadow
from .target_program import setpoint

PREPARATION_HOURS=.25
MAX_PREHEAT_HOURS=12


def native_proposal(now,*,session,physical,grid,feed,event_down,paused,net_rate,
                    zone,events=(),native_down_configured=False):
    """Bound the target to an eligible booking, with existing grid precedence."""
    def withheld(reason):
        return Shadow(None,reason,"withheld")
    if not aware(now) or not setpoint(physical.get("spa_physical_target")):
        return withheld("native_physical_target_unverified")
    if (physical.get("spa_native_mode")!="ready"
            or physical.get("spa_thermal_source")!="packet"):
        return withheld("native_thermostat_unverified")
    active_target=planned=None
    if session is not None and not paused:
        if (not aware(session.start) or not aware(session.end)
                or not session.start<session.end or not setpoint(session.target)
                or not isinstance(session.id,str) or not session.id):
            return withheld("native_booking_invalid")
        if session.start<=now<session.end:
            active_target=session.target
        elif now<session.start:
            if type(net_rate) not in (int,float) or not isfinite(net_rate) or not .1<=net_rate<=10:
                return withheld("native_rate_invalid")
            if (session.target-28)/net_rate+PREPARATION_HOURS>MAX_PREHEAT_HOURS:
                return withheld("native_preheat_exceeds_limit")
            remaining=(session.start-now).total_seconds()/3600
            if remaining<=MAX_PREHEAT_HOURS:
                local=now.astimezone(ZoneInfo(zone))
                tariff=tariff_at(local,0,0,{session.start.astimezone(local.tzinfo).date()},events)
                if tariff.allowed and tariff.preheat_eligible:
                    # Round upward to the next supported half-degree. Never
                    # exceed the booked target or use a held water reading.
                    target=min(session.target,max(28,ceil(
                        (session.target-net_rate*max(0,remaining-PREPARATION_HOURS))*2-1e-8)/2))
                    if target>28:
                        planned=target
    proposal=shadow(now,physical=physical,grid=grid,feed=feed,event_down=event_down,
        paused=paused,active_target=active_target,advice={"status":"advisory"},
        water=None,session_target=None,economic_target=planned,use_blocks=True,
        native_down_configured=native_down_configured)
    if proposal.reason in ("planned_preheat","authorized_session") and type(physical.get("spa_physical_heating")) is not bool:
        return withheld("native_heater_state_unverified")
    return proposal


def legacy_target(states,entity):
    """Read the optional benchmark as Celsius, never assume it is a measurement."""
    if not entity:
        return None,"not_configured"
    if not isinstance(entity,str) or not entity.startswith("sensor."):
        return None,"invalid_source"
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return None,"unavailable"
    if state.attributes.get("unit_of_measurement")!="°C":
        return None,"invalid_unit"
    try:
        value=float(state.state)
    except (TypeError,ValueError):
        return None,"invalid_value"
    if not isfinite(value) or not 28<=value<=40:
        return None,"invalid_value"
    return value,"reported"


def compare_legacy(proposal,value,status):
    """Compare desired half-degree setpoints; keep raw template value visible."""
    rounded=None if value is None else int(value*2+.5)/2
    delta=None if rounded is None or proposal.target is None else round(proposal.target-rounded,2)
    comparison="withheld" if delta is None else "match" if delta==0 else "would_change"
    reason=proposal.reason if value is not None else "legacy_"+status
    return Shadow(proposal.target,reason,comparison),{
        "legacy_target":value,"legacy_rounded_target":rounded,
        "legacy_target_status":status,"native_legacy_difference":delta,
        "native_legacy_comparison":comparison}
