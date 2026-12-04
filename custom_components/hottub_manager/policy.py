"""Pure central advisory policy. No hardware access."""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite

@dataclass(frozen=True)
class Context:
    observe_only: bool=True
    commissioned: bool=False
    available: bool=False
    maintenance: bool=False
    outage: bool=False
    power_down: bool=False
    manual_finished: bool=False
    paused: bool=False
    active_target: float|None=None
    planned_target: float|None=None
    pulse: bool=False
    boost: bool=False
    occupied: bool=False
    minimum: float=28
    maximum: float=40
    standby: float=28

@dataclass(frozen=True)
class Decision:
    target: float|None
    reason: str
    may_write: bool

def decide(c: Context):
    """Native frost protection remains untouched. Maintenance relinquishes control."""
    if not all(isfinite(x) for x in (c.minimum,c.maximum,c.standby)) or not c.minimum<=c.standby<=c.maximum<=40:
        return Decision(None,"unsupported_range",False)
    if not c.available or c.maintenance:
        return Decision(None,"unavailable_or_maintenance",False)
    for t in (c.active_target,c.planned_target):
        if t is not None and (not isfinite(t) or not c.minimum<=t<=c.maximum):
            return Decision(None,"invalid_target",False)
    writable=c.commissioned and not c.observe_only
    if c.outage or c.power_down:
        return Decision(c.standby,"grid_constraint",writable)
    if c.manual_finished or c.paused:
        return Decision(c.standby,"manual_finish_or_pause",writable)
    # Occupancy alone cannot start or extend heating. An authorized session
    # is required for pulses and boosts; suppress pulse when occupied.
    if c.active_target is not None:
        if c.boost:
            return Decision(c.maximum,"bounded_boost",writable)
        if c.pulse and not c.occupied:
            return Decision(c.maximum,"pre_session_pulse",writable)
        return Decision(c.active_target,"authorized_session",writable)
    if c.planned_target is not None:
        if c.pulse and not c.occupied:
            return Decision(c.maximum,"pre_session_pulse",writable)
        return Decision(c.planned_target,"planned_preheat",writable)
    return Decision(c.standby,"standby",writable)
