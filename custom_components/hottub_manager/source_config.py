"""Editable setup preferences, with backward-compatible entry data defaults."""
from math import isfinite

FIELDS=("thermostat","outside","normal_target","finish_threshold","net_rate","learn_from_mode")

def source_config(entry):
    return {**entry.data,**{k:entry.options[k] for k in FIELDS if k in entry.options}}

def outside_temperature(states, entity_id):
    """Read an optional Celsius source without querying HA with a null entity ID."""
    if not entity_id:
        return None
    state = states.get(entity_id)
    if state is None or state.attributes.get("unit_of_measurement") != "°C":
        return None
    try:
        value = float(state.state)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None

def preferences(values):
    target,threshold,rate=(values[k] for k in ("normal_target","finish_threshold","net_rate"))
    if not all(type(v) in (int,float) and isfinite(v) for v in (target,threshold,rate)):
        raise ValueError("Invalid numeric preferences")
    if not 28<=threshold<=target<=40 or not .1<=rate<=10:
        raise ValueError("Invalid temperature or rate")
    if abs(target*2-round(target*2))>1e-6:
        raise ValueError("Target must use half-degree increments")
    return {**{k:values[k] for k in FIELDS if k!="outside"},"outside":values.get("outside")}


def runtime_options(options):
    """Only schedule and its revision can change without reconstructing runtime."""
    from copy import deepcopy
    return deepcopy({k:v for k,v in options.items() if k not in ("schedule","schedule_revision")})
