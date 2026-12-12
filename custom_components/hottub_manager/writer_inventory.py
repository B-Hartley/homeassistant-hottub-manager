"""Validate explicitly reviewed competing thermostat writer inventories."""
import re

def normalize_inventory(writers):
    if not isinstance(writers,(list,tuple)) or len(writers)>100:
        raise ValueError("Invalid writer inventory")
    if any(not isinstance(e,str) or not re.fullmatch(r"(automation|script)\.[a-z0-9_]+",e) for e in writers):
        raise ValueError("Invalid writer entity")
    if len(set(writers))!=len(writers):
        raise ValueError("Duplicate writer entity")
    return sorted(writers)

def inventory_options(writers,reviewed):
    inventory=normalize_inventory(writers)
    if type(reviewed) is not bool:
        raise ValueError("Explicit review required")
    if reviewed and not any(e.startswith("automation.") for e in inventory):
        raise ValueError("A reviewed inventory needs at least one automation")
    return {"commissioning_writers":inventory,"commissioning_inventory_reviewed":reviewed}

def valid_inventory(writers):
    try:
        return any(e.startswith("automation.") for e in normalize_inventory(writers))
    except ValueError:
        return False


def writer_report(states,options):
    """One read-only view of the reviewed inventory and live execution status.

    An idle script or disabled automation is not a hardware lock. Never
    discover or attest completeness merely from the presence of entities.
    """
    reviewed=options.get("commissioning_inventory_reviewed") is True
    writers=options.get("commissioning_writers")
    blockers=[] if reviewed else ["Writer inventory not reviewed"]
    rows=[]
    if not valid_inventory(writers):
        blockers.append("Configure a valid list of competing automations and scripts")
        return {"reviewed":reviewed,"valid":False,"writers":rows,"blockers":blockers}
    for entity in normalize_inventory(writers):
        state=states.get(entity)
        current=state.attributes.get("current") if state is not None else None
        count=current if type(current) is int and 0<=current<=1000000 else None
        status=state.state if state is not None and state.state in ("on","off") else "unavailable"
        if status=="unavailable":
            reason="unavailable"
        elif status!="off":
            reason="enabled or running"
        elif count!=0:
            reason="active or unverified execution count"
        else:
            reason=None
        rows.append({"entity":entity,"kind":entity.split(".",1)[0],
                     "state":status,"current":count,"clear":reason is None,
                     "reason":reason})
        if reason is not None:
            blockers.append(entity+": "+reason)
    return {"reviewed":reviewed,"valid":True,"writers":rows,"blockers":blockers}
