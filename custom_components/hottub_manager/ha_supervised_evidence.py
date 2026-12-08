"""Independent HA evidence for a supervised downward setpoint test.

The administrator must explicitly review the complete writer inventory.
An off automation may still be triggered manually; this is not an exclusive
hardware lock. Scripts must be idle and must not be invoked during testing.
No state changes or service calls occur here.
"""
from math import isfinite
from .automatic_evidence import read_evidence,fresh_value
from .grid_inputs import read_grid
from .event_inputs import read_events,active_down,control_events,Feed
from .actuator import valid
from .supervised_test import Evidence
from .source_config import source_config

def writers_suspended(states,options):
    writers=options.get("commissioning_writers")
    if options.get("commissioning_inventory_reviewed") is not True:
        return False
    if not isinstance(writers,(list,tuple)) or not writers or len(writers)>100:
        return False
    if not all(isinstance(entity,str) and entity.startswith(("automation.","script.")) for entity in writers):
        return False
    if len(set(writers))!=len(writers) or not any(e.startswith("automation.") for e in writers):
        return False
    for entity in writers:
        state=states.get(entity)
        if state is None or state.state!="off":
            return False
        current=state.attributes.get("current")
        if type(current) is not int or current!=0:
            return False
    return True

def grid_clear(states,options,now):
    grid=read_grid(states,options)
    feed=read_events(states,options,now)
    if grid.outage!="clear" or feed.status not in ("fresh","not_configured"):
        return False
    # A current source heartbeat is mandatory for locally mapped grid signals.
    for key in ("outage_entity","power_down_entity"):
        entity=options.get(key)
        if entity and fresh_value(states,entity,now) is None:
            return False
    if not (grid.power_down=="clear" or
            (grid.power_down=="not_configured" and options.get("octopus_power_down_events") and feed.status=="fresh")):
        return False
    return not active_down(Feed(control_events(feed.events),feed.status),now)

async def administrator(hass,actor):
    if not isinstance(actor,str) or not actor.strip():
        return False
    user=await hass.auth.async_get_user(actor)
    return bool(user is not None and user.is_admin is True and user.is_active is True)

async def supervised_evidence(hass,entry,transport,actor,now):
    """Re-read evidence on each authorization; unknowns fail closed."""
    try:
        admin=await administrator(hass,actor)
        if not admin:
            return Evidence(False,False,False,False,False,False)
        entity=source_config(entry)["thermostat"]
        physical=await transport.read()
        state=hass.states.get(entity)
        target=state.attributes.get("temperature") if state is not None else None
        agreement=(state is not None and state.state not in ("unknown","unavailable")
                   and type(target) in (int,float) and isfinite(target)
                   and valid(physical,target) and abs(physical.target-target)<1e-6)
        # Read local state after asynchronous physical read, not before it.
        options=entry.options
        stamp=now()
        activity=read_evidence(hass.states,options.get("activity_bindings",{}),stamp)
        return Evidence(admin,writers_suspended(hass.states,options),
                        grid_clear(hass.states,options,stamp),
                        activity.people is False and activity.jets is False,
                        activity.lid=="closed",agreement)
    except Exception:
        return Evidence(False,False,False,False,False,False)
