"""Immutable observer-to-actuator hand-off. Never authorization."""
from dataclasses import dataclass
from math import isfinite

MAX_AGE=45
STANDBY_REASONS=frozenset(("standby","manual_finish_or_pause","grid_constraint"))
REASONS=STANDBY_REASONS|{"planned_preheat","authorized_session"}

def number(v,lo,hi):
    return type(v) in (int,float) and isfinite(v) and lo<=v<=hi

def setpoint(v):
    return number(v,28,40) and abs(v*2-round(v*2))<1e-6

@dataclass(frozen=True)
class TargetProgram:
    source: str
    observed: float
    before: float
    target: float
    reason: str
    schedule_revision: int
    session_revision: int
    booking: str|None

    def usable(self,now):
        return (isinstance(self.source,str) and self.source.startswith("climate.")
                and type(now) in (int,float) and type(self.observed) in (int,float)
                and number(now-self.observed,0,MAX_AGE)
                and setpoint(self.before) and setpoint(self.target)
                and isinstance(self.reason,str) and self.reason in REASONS
                and type(self.schedule_revision) is int and self.schedule_revision>=0
                and type(self.session_revision) is int and self.session_revision>=0
                and (self.reason not in STANDBY_REASONS or self.target==28)
                and (self.reason not in ("authorized_session","planned_preheat")
                     or isinstance(self.booking,str) and bool(self.booking)))

def build_program(shadow,physical,*,source,observed,now,schedule_revision,
                  session_revision,booking,active_target,advice):
    if (physical.get("spa_status")!="fresh_high_range"
            or physical.get("spa_target_agreement")!="match"
            or physical.get("spa_native_mode")!="ready"
            or physical.get("spa_thermal_source")!="packet"
            or not number(physical.get("spa_physical_water"),20,42)
            or type(physical.get("spa_physical_heating")) is not bool):
        return None,"physical_evidence"
    if shadow.comparison not in ("match","would_change") or shadow.target is None:
        return None,"shadow_withheld"
    if shadow.reason not in REASONS:
        return None,"unsupported_temporary_objective"
    if (shadow.reason in ("planned_preheat","authorized_session")
            and physical.get("spa_water_report_may_be_held") is True):
        return None,"water_measurement_uncertain"
    if shadow.reason=="planned_preheat" and (advice.get("status")!="advisory"
                                               or advice.get("method")!="thermostat"):
        return None,"thermostat_forecast_required"
    if shadow.reason=="authorized_session" and (active_target!=shadow.target
                                                   or advice.get("maintenance_forecast")=="infeasible"):
        return None,"session_objective_unverified"
    program=TargetProgram(source,observed,physical.get("spa_physical_target"),shadow.target,
                          shadow.reason,schedule_revision,session_revision,booking)
    return (program,"candidate") if program.usable(now) else (None,"invalid_or_stale_program")
