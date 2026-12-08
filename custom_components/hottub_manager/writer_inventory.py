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
