"""Read-only opportunities for future temperature-refresh experiments.

This is a moving preview, not a timer, permit, or request queue. No consumer
may treat it as authority. In particular, never wait past native preheat
due while trying to measure. A physical trial must establish efficacy first.
"""
from datetime import timedelta,timezone
from .native_schedule import valid_booking
from .session_readiness import SessionReadiness,WINDOW_SECONDS
from .tariff_windows import aware
from .target_program import number,setpoint

PREHEAT_LEAD=300
BOOKING_LEAD=180
OBSERVATION_SECONDS=120


def preview(now,session,physical,native_timing,*,paused,grid_clear,quiet,prior_at=None):
    """Describe possible windows; all times are instants, including DST folds."""
    result={"measurement_preheat_status":"no_booking",
            "measurement_preheat_at":None,"measurement_preheat_deadline":None,
            "measurement_booking_status":"no_booking",
            "measurement_booking_at":None,"measurement_booking_deadline":None}
    if not aware(now) or not valid_booking(session):
        return result
    now=now.astimezone(timezone.utc)
    start=session.start.astimezone(timezone.utc)
    if now>=start:
        result.update(measurement_preheat_status="window_closed",
                      measurement_booking_status="window_closed")
        return result
    if paused is not False:
        result.update(measurement_preheat_status="paused",measurement_booking_status="paused")
        return result

    def conditions():
        if grid_clear is not True:
            return "grid_unverified_or_blocked"
        if (physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_thermal_source")!="packet"
                or physical.get("spa_target_agreement")!="match"
                or physical.get("spa_native_mode")!="ready"
                or not setpoint(physical.get("spa_physical_target"))
                or not number(physical.get("spa_packet_age"),0,10)):
            return "physical_unverified"
        if physical.get("spa_circulation") is True:
            return "circulation_in_progress"
        if physical.get("spa_physical_heating") is True:
            return "heating_in_progress"
        if (physical.get("spa_circulation") is not False
                or physical.get("spa_physical_heating") is not False
                or physical.get("spa_physical_pump1")!="Off"
                or physical.get("spa_physical_pump2")!="Off"):
            return "idle_unverified"
        if quiet is not True:
            return "occupancy_or_lid_unverified"
        return "candidate_only"

    def window(prefix,at,deadline):
        result[prefix+"_at"]=at
        result[prefix+"_deadline"]=deadline
        if now<at:
            status="preview_pending"
        elif now>deadline:
            status="window_closed"
        else:
            status=conditions()
        result[prefix+"_status"]=status

    sample=SessionReadiness.sample(now,physical)
    basis=native_timing.get("native_schedule_basis")
    due=native_timing.get("native_schedule_start")
    if native_timing.get("native_schedule_committed") is True:
        result["measurement_preheat_status"]="preheat_committed"
    elif sample is not None and number(sample[1],28,40):
        result["measurement_preheat_status"]="qualified_report_available"
    elif basis=="provisional_cooling_lower":
        result["measurement_preheat_status"]="provisional_estimate_available"
    elif basis!="standby_assumption" or not aware(due):
        result["measurement_preheat_status"]="timing_unavailable"
    else:
        due=due.astimezone(timezone.utc)
        if due>start:
            result["measurement_preheat_status"]="timing_unavailable"
        else:
            window("measurement_preheat",due-timedelta(seconds=PREHEAT_LEAD),
                   due-timedelta(seconds=OBSERVATION_SECONDS))

    # A prior qualified report in the existing booking assessment window is
    # sufficient for the readiness audit, even if circulation has stopped.
    stamps=[stamp for stamp in (prior_at,sample[0] if sample is not None else None)
            if aware(stamp) and start-timedelta(seconds=WINDOW_SECONDS)<=stamp<=now]
    if stamps:
        result["measurement_booking_status"]="qualified_report_available"
    else:
        window("measurement_booking",start-timedelta(seconds=BOOKING_LEAD),
               start-timedelta(seconds=OBSERVATION_SECONDS))
    return result
