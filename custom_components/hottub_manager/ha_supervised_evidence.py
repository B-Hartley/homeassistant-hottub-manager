"""Independent HA evidence for a supervised downward setpoint test.

The administrator must explicitly review the complete writer inventory.
An off automation may still be triggered manually; this is not an exclusive
hardware lock. Scripts must be idle and must not be invoked during testing.
No state changes or service calls occur here.
"""
from math import isfinite
from dataclasses import replace
from .activity_inputs import read_signals
from time import monotonic
from .automatic_evidence import read_evidence,source_evidence,activity_source
from .grid_inputs import read_grid
from .event_inputs import read_events,active_down,control_events,Feed
from .actuator import valid,probe_idle
from .supervised_test import Evidence,downward_candidate
from .source_config import source_config
from .writer_inventory import writer_report

def writer_blockers(states,options):
    return writer_report(states,options)["blockers"]

def writers_suspended(states,options):
    return not writer_blockers(states,options)

def grid_blockers(states,options,now,*,grid_sample=None,allow_planned_down=False):
    grid=read_grid(states,options)
    feed=read_events(states,options,now)
    blockers=[]
    if grid.outage!="clear":
        blockers.append("Grid supply not confirmed available")
    if feed.status not in ("fresh","not_configured"):
        blockers.append("Electricity event feed: "+feed.status)
    for key in ("outage_entity","power_down_entity"):
        entity=options.get(key)
        if entity:
            _,reason,_=source_evidence(states,entity,now)
            if reason!="fresh" and not (key=="outage_entity" and verified_grid_sample(grid_sample,entity,options)):
                blockers.append(entity+": "+reason.replace("_"," "))
    if not (grid.power_down=="clear" or
            (allow_planned_down and grid.power_down=="active") or
            (grid.power_down=="not_configured" and options.get("octopus_power_down_events") and feed.status=="fresh")):
        blockers.append("Power Down clearance not confirmed")
    if not allow_planned_down and active_down(Feed(control_events(feed.events),feed.status),now):
        blockers.append("Power Down active or starting within five minutes")
    return blockers

def planned_power_down(states,options,now,*,grid_sample=None):
    """Known planned restraint, never an outage or an unknown grid/feed state."""
    if grid_blockers(states,options,now,grid_sample=grid_sample,allow_planned_down=True):
        return False
    grid=read_grid(states,options)
    feed=read_events(states,options,now)
    return (grid.power_down=="active" or
            active_down(Feed(control_events(feed.events),feed.status),now))

def age_grid_sample(sample,started,finished):
    """Conservatively include all time since the direct query began."""
    if not isinstance(sample,dict):
        return None
    age=sample.get("age_seconds")
    elapsed=finished-started
    if type(age) not in (int,float) or not 0<=age<=5 or not 0<=elapsed<=5:
        return None
    return {**sample,"age_seconds":max(age,elapsed)}

def verified_grid_sample(sample,entity,options):
    return (isinstance(sample,dict) and sample.get("entity")==entity
            and sample.get("method")=="powerwall_direct_grid_status"
            and sample.get("status")=="fresh"
            and type(sample.get("age_seconds")) in (int,float)
            and 0<=sample["age_seconds"]<=5
            and options.get("outage_inverted") is True)

def grid_clear(states,options,now):
    return not grid_blockers(states,options,now)

def corroborate_activity(states,options,physical,evidence,sources):
    """Check raw signals and both physical pumps when source timestamps are absent."""
    if options.get("control_strategy")!="native":
        return evidence
    signals=read_signals(states,options.get("activity_bindings",{}))
    def eligible(key):
        return (sources[key]["method"]=="source_timestamp"
                and sources[key]["status"]=="missing_source_timestamp")
    pumps=(physical is not None and physical.available is True and physical.fresh is True
           and physical.celsius is True and physical.pump1=="Off" and physical.pump2=="Off")
    return replace(evidence,
        unoccupied=evidence.unoccupied or (eligible("people") and signals.people is False and pumps),
        lid_closed=evidence.lid_closed or (eligible("lid") and signals.lid=="closed"))


def evidence_report(states,options,entity,physical,admin,now,*,grid_sample=None):
    """Shared read-only explanation of the same conditions used for authorization."""
    bindings=options.get("activity_bindings",{})
    atomic=options.get("activity_evidence_bindings",{})
    activity=read_evidence(states,bindings,now,atomic_bindings=atomic)
    sources={key:activity_source(states,bindings,atomic,key,now)[1] for key in ("people","lid")}
    for key,source in (("outage",options.get("outage_entity")),("power_down",options.get("power_down_entity"))):
        _,reason,age=source_evidence(states,source,now)
        sources[key]={"entity":source,"status":reason,"age_seconds":age}
    if verified_grid_sample(grid_sample,options.get("outage_entity"),options):
        sources["outage"]=dict(grid_sample)
    def explain(key,fallback):
        source=sources[key]
        if source["status"]=="fresh":
            return fallback
        return (source["entity"] or key)+": "+source["status"].replace("_"," ")
    state=states.get(entity)
    target=state.attributes.get("temperature") if state is not None else None
    agreement=(physical is not None and state is not None
               and state.state not in ("unknown","unavailable")
               and type(target) in (int,float) and isfinite(target)
               and valid(physical,target) and abs(physical.target-target)<1e-6)
    # Both pumps must be independently confirmed off in the same fresh
    # physical snapshot. HA entity states alone cannot prove pump inactivity.
    pumps_clear=(physical is not None and physical.available and physical.fresh
                 and physical.celsius and physical.pump1=="Off" and physical.pump2=="Off")
    inventory=writer_report(states,options)
    checks={
        "administrator":[] if admin is True else ["Active administrator required"],
        "writers":inventory["blockers"],
        "grid":grid_blockers(states,options,now,grid_sample=grid_sample),
        "occupancy":([] if activity.people is False else
            [explain("people","Occupancy not confirmed clear by fresh source data")])+
            ([] if pumps_clear else ["Both jet pumps must be confirmed off by a fresh physical spa packet"]),
        "lid":[] if activity.lid=="closed" else [explain("lid","Lid not confirmed closed by fresh source data")],
        "physical":([] if agreement else ["Fresh High-range physical setpoint agreement required"])+
            ([] if physical is not None and physical.native_mode=="ready" else ["Physical native Ready mode not confirmed"]),
    }
    evidence=Evidence(*(not checks[k] for k in ("administrator","writers","grid","occupancy","lid","physical")))
    target=downward_candidate(physical) if agreement else None
    test_reason=("available" if target is not None else "at_standby" if agreement
                 and physical.native_mode=="ready" and physical.target==28 else "unavailable")
    local=corroborate_activity(states,options,physical,evidence,sources)
    native=options.get("control_strategy")=="native"
    local_blockers={key:issues for key,issues,clear in zip(checks,checks.values(),
        (local.administrator,local.writers_suspended,local.grid_clear,
         local.unoccupied,local.lid_closed,local.physical_agreement)) if not clear}
    local_preview={"supported":native,"checks_clear_if_witnessed":native and local.clear,
        "candidate_available":native and target is not None,
        "enabled":options.get("supervised_test_enabled") is True and options.get("lighting_test_enabled") is not True,
        "blockers":local_blockers if native else {},
        "requires_local_confirmation":True,"authorization":False}
    probe_target=physical.target if native and agreement and probe_idle(physical) else None
    probe_preview={"supported":native,"candidate_available":probe_target is not None,
                   "target":probe_target,"checks_clear_if_witnessed":native and local.clear,
                   "enabled":local_preview["enabled"],"authorization":False}
    return evidence,{"checks":checks,"all_checks_clear":evidence.clear,
                     "measurement_probe_preview":probe_preview,
                     "local_test_preview":local_preview,
                     "physical_commands_enabled":False,"sources":sources,
                     "writer_inventory":inventory,
                     "test_preview":{"before":physical.target if target is not None else None,
                                     "target":target,
                                     "candidate_available":target is not None,
                                     "candidate_reason":test_reason,
                                     "evidence_clear":evidence.clear,
                                     "enabled":options.get("supervised_test_enabled") is True,
                                     "authorization":False}}

async def administrator(hass,actor):
    if not isinstance(actor,str) or not actor.strip():
        return False
    user=await hass.auth.async_get_user(actor)
    return bool(user is not None and user.is_admin is True and user.is_active is True)

async def supervised_evidence(hass,entry,transport,actor,now,*,grid_reader=None,locally_witnessed=False,continuing=False):
    """Re-read evidence on each authorization; unknowns fail closed."""
    try:
        admin=await administrator(hass,actor)
        if not admin:
            return Evidence(False,False,False,False,False,False)
        entity=source_config(entry)["thermostat"]
        # Finish the grid query before taking the final physical reading.
        grid_started=monotonic()
        grid_sample=await grid_reader() if grid_reader is not None else None
        admin=await administrator(hass,actor)
        physical=await transport.read()
        grid_sample=age_grid_sample(grid_sample,grid_started,monotonic())
        evidence,report=evidence_report(hass.states,entry.options,entity,physical,admin,now(),grid_sample=grid_sample)
        if locally_witnessed is True or continuing is True:
            return corroborate_activity(hass.states,entry.options,physical,evidence,report["sources"])
        return evidence
    except Exception:
        return Evidence(False,False,False,False,False,False)
