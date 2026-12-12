"""Read-only shadow setpoint suggestions. Never imports a device transport."""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite,ceil
from .policy import Context,decide

@dataclass(frozen=True)
class Shadow:
    target: float|None
    reason: str
    comparison: str

def shadow(now, *, physical, grid, feed, event_down, paused, active_target,
           advice, water, session_target, occupied=False, pulse=False, boost=False,
           native_down_configured=False, economic_target=None, use_blocks=False, scheduled_pulse=False):
    """Only use validated physical readback and explicit grid clearance.
    A duty-cycle plan is not a thermostat program: shadow preheat is a
    bounded hypothesis, recomputed each refresh, not a command.
    """
    current=physical.get("spa_physical_target")
    if physical.get("spa_status")!="fresh_high_range" or physical.get("spa_target_agreement")!="match" or type(current) not in (int,float) or not isfinite(current):
        status=physical.get("spa_status")
        agreement=physical.get("spa_target_agreement")
        if status in ("snapshot_unavailable","stale_packet","disconnected","unsupported_range_or_scale"):
            reason="physical_"+status
        elif status=="fresh_high_range" and agreement in ("mismatch","unknown"):
            reason="physical_target_"+agreement
        else:
            reason="physical_readback_unverified"
        return Shadow(None,reason,"withheld")
    if physical.get("spa_native_mode") not in (None,"legacy_unknown","ready"):
        return Shadow(None,"native_mode_inhibited","withheld")
    if grid.outage=="unknown" or grid.power_down=="unknown" or feed.status not in ("fresh","not_configured"):
        return Shadow(None,"grid_evidence_unknown","withheld")
    constrained=grid.outage=="active" or grid.power_down=="active" or event_down
    if not constrained and (grid.outage!="clear" or not (grid.power_down=="clear" or (grid.power_down=="not_configured" and native_down_configured and feed.status=="fresh"))):
        return Shadow(None,"grid_clearance_unverified","withheld")
    planned=None
    if not constrained and not paused and active_target is None:
        if scheduled_pulse is True and occupied is False:
            planned=session_target
            pulse=True
        elif advice.get("status")=="fallback":
            if use_blocks:
                planned=economic_target
            else:
                return Shadow(None,"fallback_requires_validated_inputs","withheld")
        elif advice.get("status") not in ("advisory","no_booking"):
            status=advice.get("status")
            known=("infeasible","native_rates_unavailable","native_rates_incomplete",
                   "invalid_planning_inputs","awaiting_calibration_or_tariffs","grid_blocked_or_unknown","packet_water_unknown","water_measurement_uncertain")
            reason="economic_"+status if status in known else "economic_plan_unavailable"
            return Shadow(None,reason,"withheld")
        elif advice.get("status")=="advisory":
            start=advice.get("heat_start")
            if start is not None and (not isinstance(start,datetime) or start.tzinfo is None or start.utcoffset() is None):
                return Shadow(None,"invalid_plan_time","withheld")
            if use_blocks:
                planned=economic_target
            elif start is not None and start<=now:
                if type(water) not in (int,float) or not isfinite(water) or not 28<=water<=40 or type(session_target) not in (int,float) or not isfinite(session_target) or not 28<=session_target<=40:
                    return Shadow(None,"invalid_preheat_input","withheld")
                # Hypothetical half-degree setpoint, capped at 40 C.
                # A thermal duty forecast cannot guarantee device duty.
                planned=min(40,max(session_target,ceil((water+.5)*2)/2))
    decision=decide(Context(available=True,observe_only=True,commissioned=False,
        outage=grid.outage=="active",power_down=grid.power_down=="active" or event_down,
        paused=paused,active_target=active_target,planned_target=planned,
        occupied=occupied,pulse=pulse,boost=boost))
    target=decision.target
    if target is None:
        return Shadow(None,decision.reason,"withheld")
    if abs(target*2-round(target*2))>1e-6:
        return Shadow(None,"unsupported_setpoint_increment","withheld")
    return Shadow(target,decision.reason,"match" if abs(target-current)<1e-6 else "would_change")

class ShadowStability:
    """Require sustained economic suggestions; never retain a stale heat target.

    This is an observer diagnostic, not a thermostat minimum-run controller.
    Immediate safety, pause and authorized-session decisions bypass the filter.
    """
    def __init__(self):
        self.key=None
        self.since=None
        self.last=None

    def update(self,now,proposal):
        if proposal.reason not in ("planned_preheat","standby") or proposal.target is None:
            self.key=self.since=self.last=None
            return proposal
        key=(proposal.reason,proposal.target)
        if self.key!=key or self.last is None or not 0<now-self.last<=90:
            self.key=key
            self.since=now
        self.last=now
        if now-self.since<180:
            return Shadow(None,"economic_plan_stabilizing","withheld")
        return proposal
