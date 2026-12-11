"""Advisory readiness checklist, never an authorization to write."""
from .physical_observation import thermal_status
def readiness(validation,audit,physical,grid,feed,event_down,native_down,tariff_status,hysteresis,*,maintenance_forecast=None):
    blockers=[]
    if validation.get("validation_status")!="within_provisional_limits" or validation.get("validation_source")!="packet":
        blockers.append("thermal_validation")
    observed=audit.get("shadow_audit_minutes",0)
    withheld=audit.get("shadow_withheld_minutes",0)
    if observed<720:
        blockers.append("shadow_coverage")
    if observed and withheld/observed>.1:
        blockers.append("shadow_withheld")
    if physical.get("spa_status")!="fresh_high_range" or physical.get("spa_target_agreement")!="match":
        blockers.append("physical_readback")
    if thermal_status(physical)!="packet_numeric":
        blockers.append("physical_thermal_evidence")
    if physical.get("spa_water_report_may_be_held") is True:
        blockers.append("water_measurement_uncertain")
    if physical.get("spa_native_mode")!="ready":
        blockers.append("native_ready_mode")
    if (grid.outage!="clear" or event_down or feed.status not in ("fresh","not_configured")
            or not (grid.power_down=="clear" or (grid.power_down=="not_configured" and native_down and feed.status=="fresh"))):
        blockers.append("grid_clearance")
    if tariff_status not in ("advisory","active_session","no_booking") or maintenance_forecast=="infeasible":
        blockers.append("tariff_forecast")
    if hysteresis.get("hysteresis_status")!="provisional" or hysteresis.get("hysteresis_source")!="packet":
        blockers.append("thermostat_switching")
    # No combination of diagnostics can enable an actuator.
    return {"commissioning_status":"review_required" if not blockers else "collecting_or_blocked",
            "commissioning_blockers":", ".join(blockers) or "manual review and supervised testing required"}
