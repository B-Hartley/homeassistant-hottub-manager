"""Read-only summary for dashboards and HA notification automations.

History never implies current physical demand or permission to resume.
"""
from .target_program import setpoint


def control_health(status):
    if not isinstance(status,dict):
        return "unavailable",{"attention_required":True}
    state=status.get("state")
    automatic=status.get("automatic_controller") or {}
    demand=status.get("automatic_demand") or {}
    history=status.get("last_acknowledged_command") or {}
    if not all(isinstance(v,dict) for v in (automatic,demand,history)):
        return "unavailable",{"attention_required":True}
    enabled=automatic.get("enabled") is True
    running=automatic.get("running") is True
    armed=automatic.get("armed") is True
    target=history.get("target")
    attrs={"acceptance_enabled":enabled,"scheduler_running":running,
           "last_confirmed_target":target if setpoint(target) else None,
           "last_confirmed_target_is_history":True,
           "attention_required":False}
    if state in ("recovery_required","journal_unavailable") or demand.get("state")=="uncertain":
        health="recovery_required"
    elif state == "schedule_waiting" and enabled and not running and not armed:
        health = "schedule_waiting"
        attrs["waiting_reason"] = automatic.get("last_outcome")
    elif state == "waiting_for_power_down" and enabled and not running and not armed:
        health = "waiting_for_power_down"
    elif demand.get("review_required") is True:
        health="review_required"
    elif state=="automatic_grid_paused" and running and armed and enabled:
        health="grid_paused"
    elif state in ("automatic_source_paused", "automatic_manual_hold") and running and armed and enabled:
        health = state.removeprefix("automatic_")
    elif state=="automatic_armed" and running and armed and enabled:
        health="active"
    elif state=="automatic_releasing" and running:
        health="releasing"
    elif state=="automatic_draining" and running:
        health="draining"
    elif state=="disarmed" and not running and not armed:
        if enabled:
            health="acceptance_required"
        else:
            health="observation_only"
    else:
        health="unavailable"
    attrs["attention_required"]=health in ("recovery_required","review_required",
                                         "acceptance_required","unavailable")
    return health,attrs
