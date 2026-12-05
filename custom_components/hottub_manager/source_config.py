"""Editable setup preferences, with backward-compatible entry data defaults."""
from math import isfinite

FIELDS=("thermostat","outside","normal_target","finish_threshold","net_rate","learn_from_mode")

def source_config(entry):
    return {**entry.data,**{k:entry.options[k] for k in FIELDS if k in entry.options}}

def preferences(values):
    target,threshold,rate=(values[k] for k in ("normal_target","finish_threshold","net_rate"))
    if not all(type(v) in (int,float) and isfinite(v) for v in (target,threshold,rate)):
        raise ValueError("Invalid numeric preferences")
    if not 28<=threshold<=target<=40 or not .1<=rate<=10:
        raise ValueError("Invalid temperature or rate")
    if abs(target*2-round(target*2))>1e-6:
        raise ValueError("Target must use half-degree increments")
    return {**{k:values[k] for k in FIELDS if k!="outside"},"outside":values.get("outside")}
