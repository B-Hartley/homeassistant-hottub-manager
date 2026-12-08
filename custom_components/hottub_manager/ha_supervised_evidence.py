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

def writer_blockers(states,options):
    writers=options.get("commissioning_writers")
    blockers=[]
    if options.get("commissioning_inventory_reviewed") is not True:
        blockers.append("Writer inventory not reviewed")
    if (not isinstance(writers,(list,tuple)) or not writers or len(writers)>100
            or not all(isinstance(e,str) and e.startswith(("automation.","script.")) for e in writers)
            or len(set(writers))!=len(writers) or not any(e.startswith("automation.") for e in writers)):
        return blockers+["Configure a valid list of competing automations and scripts"]
    for entity in writers:
        state=states.get(entity)
        if state is None or state.state in ("unknown","unavailable"):
            blockers.append(entity+": unavailable")
        elif state.state!="off":
            blockers.append(entity+": enabled or running")
        elif type(state.attributes.get("current")) is not int or state.attributes["current"]!=0:
            blockers.append(entity+": active or unverified execution count")
    return blockers

def writers_suspended(states,options):
    return not writer_blockers(states,options)

def grid_blockers(states,options,now):
    grid=read_grid(states,options)
    feed=read_events(states,options,now)
    blockers=[]
    if grid.outage!="clear":
        blockers.append("Grid supply not confirmed available")
    if feed.status not in ("fresh","not_configured"):
        blockers.append("Electricity event feed: "+feed.status)
    for key in ("outage_entity","power_down_entity"):
        entity=options.get(key)
        if entity and fresh_value(states,entity,now) is None:
            blockers.append(entity+": missing or stale source heartbeat")
    if not (grid.power_down=="clear" or
            (grid.power_down=="not_configured" and options.get("octopus_power_down_events") and feed.status=="fresh")):
        blockers.append("Power Down clearance not confirmed")
    if active_down(Feed(control_events(feed.events),feed.status),now):
        blockers.append("Power Down active or starting within five minutes")
    return blockers

def grid_clear(states,options,now):
    return not grid_blockers(states,options,now)

def evidence_report(states,options,entity,physical,admin,now):
    """Shared read-only explanation of the same conditions used for authorization."""
    activity=read_evidence(states,options.get("activity_bindings",{}),now)
    state=states.get(entity)
    target=state.attributes.get("temperature") if state is not None else None
    agreement=(physical is not None and state is not None
               and state.state not in ("unknown","unavailable")
               and type(target) in (int,float) and isfinite(target)
               and valid(physical,target) and abs(physical.target-target)<1e-6)
    checks={
        "administrator":[] if admin is True else ["Active administrator required"],
        "writers":writer_blockers(states,options),
        "grid":grid_blockers(states,options,now),
        "occupancy":([] if activity.people is False else
            ["Occupancy not confirmed clear by fresh source data"])+
            ([] if activity.jets is False else ["Jet pumps not confirmed off by fresh source data"]),
        "lid":[] if activity.lid=="closed" else ["Lid not confirmed closed by fresh source data"],
        "physical":[] if agreement else ["Fresh High-range physical setpoint agreement required"],
    }
    evidence=Evidence(*(not checks[k] for k in ("administrator","writers","grid","occupancy","lid","physical")))
    return evidence,{"checks":checks,"all_checks_clear":evidence.clear,
                     "physical_commands_enabled":False}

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
        evidence,_=evidence_report(hass.states,entry.options,entity,physical,admin,now())
        return evidence
    except Exception:
        return Evidence(False,False,False,False,False,False)
