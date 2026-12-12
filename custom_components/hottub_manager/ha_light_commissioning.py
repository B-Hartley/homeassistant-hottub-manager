"""HA evidence and ownership bridge for explicit lighting commissioning."""
from time import monotonic,time
from .automatic_evidence import activity_source
from .ha_supervised_evidence import administrator,grid_blockers,age_grid_sample
from .writer_inventory import inventory_options,writer_report
from .source_config import source_config,runtime_options
from .light_commissioning import LightCommissioning
from .light_journal import FlashJournal

def lighting_options(writers,reviewed,enabled):
    result=inventory_options(writers,reviewed)
    if type(enabled) is not bool or (enabled and not reviewed):
        raise ValueError("Lighting test requires separate explicit writer review")
    return {"lighting_writers":result["commissioning_writers"],
            "lighting_inventory_reviewed":reviewed,"lighting_test_enabled":enabled}

def writer_status(states,options):
    return writer_report(states,{"commissioning_writers":options.get("lighting_writers"),
        "commissioning_inventory_reviewed":options.get("lighting_inventory_reviewed")})

def preflight(states,options,now):
    bindings=options.get("activity_bindings",{})
    atomic=options.get("activity_evidence_bindings",{})
    inventory=writer_status(states,options)
    blockers=list(inventory["blockers"])
    if options.get("lighting_test_enabled") is not True:
        blockers.append("Lighting test disabled")
    if options.get("supervised_test_enabled") is True:
        blockers.append("Disable thermostat test before lighting commissioning")
    for role,expected in (("people","off"),("lid","closed")):
        value,details=activity_source(states,bindings,atomic,role,now)
        if role=="lid":
            from .activity_inputs import normalize_lid
            value=normalize_lid(value)
        if details["status"]!="fresh" or value!=expected:
            blockers.append(role+": "+details["status"] if details["status"]!="fresh"
                            else role+": not confirmed clear")
    if not bindings.get("lights"):
        blockers.append("Spa light not mapped")
    return {"blockers":blockers,"writer_inventory":inventory,"authorization":False,
            "enabled":options.get("lighting_test_enabled") is True}

def create_owner(hass,entry,grid_reader,is_open):
    from homeassistant.helpers.storage import Store
    from homeassistant.core import Context
    from homeassistant.util import dt as dt_util
    from .ha_light_transport import create_pinned_light_transport
    async def admin(actor):
        return is_open() and await administrator(hass,actor) and is_open()
    async def evidence(actor):
        if not is_open() or preflight(hass.states,entry.options,dt_util.now())["blockers"]:
            return False
        started=monotonic()
        grid=await grid_reader()
        if not await admin(actor):
            return False
        grid=age_grid_sample(grid,started,monotonic())
        now=dt_util.now()
        return (is_open() and not preflight(hass.states,entry.options,now)["blockers"]
                and not grid_blockers(hass.states,entry.options,now,grid_sample=grid))
    def configuration():
        return (source_config(entry),runtime_options(entry.options))
    def transport(actor):
        pinned=configuration()
        def guard():
            return (is_open() and configuration()==pinned
                    and owner.transmission_current()
                    and not preflight(hass.states,entry.options,dt_util.now())["blockers"])
        return create_pinned_light_transport(hass,source_config(entry)["thermostat"],
            entry.options.get("activity_bindings",{}).get("lights"),monotonic,Context(user_id=actor),guard=guard)
    owner=LightCommissioning(FlashJournal(Store(hass,1,
        f"hottub_manager.{entry.entry_id}.lighting_flash")),transport,admin,evidence,
        configuration,monotonic,time)
    return owner
