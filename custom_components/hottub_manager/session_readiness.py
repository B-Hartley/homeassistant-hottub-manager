"""Read-only booking-start temperature assessment.

Keep the last assessment in memory; HA sensor history can record it.
A qualified circulation report is a measurement opportunity, not a probe
timestamp. Never infer readiness from a thermostat setpoint, retained idle
water, or a model estimate. No control or schedule decisions consume this.
"""
from datetime import timedelta,timezone
from .native_schedule import valid_booking
from .tariff_windows import aware
from .target_program import number,setpoint

WINDOW_SECONDS=300


class SessionReadiness:
    def __init__(self):
        self.pending=None
        self.before=None
        self.completed=None
        self.last={"session_readiness_status":"not_assessed"}

    @staticmethod
    def sample(now,physical):
        water=physical.get("spa_physical_water")
        age=physical.get("spa_packet_age")
        if (physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_thermal_source")!="packet"
                or physical.get("spa_target_agreement")!="match"
                or physical.get("spa_water_sampling") not in ("flow_sample","post_flow_report")
                or physical.get("spa_sampling_uncertain") is not False
                or physical.get("spa_water_report_may_be_held") is not False
                or not number(age,0,10) or not number(water,20,42)):
            return None
        target=physical.get("spa_physical_target")
        return (now-timedelta(seconds=age),water,target if setpoint(target) else None)

    def finish(self,key,start,target,sample):
        self.completed=key
        self.pending=self.before=None
        self.last={"session_readiness_status":"no_qualified_sample",
                   "session_readiness_start":start,"session_readiness_target":target,
                   "session_readiness_water":None,"session_readiness_sample_at":None,
                   "session_readiness_setpoint":None,"session_readiness_offset_seconds":None,
                   "session_readiness_shortfall":None}
        if sample is not None:
            stamp,water,physical_target=sample
            offset=(stamp-start).total_seconds()
            self.last.update(session_readiness_status=("sample_at_or_before_start" if offset<=0
                                                         else "sample_after_start"),
                             session_readiness_water=water,session_readiness_sample_at=stamp,
                             session_readiness_setpoint=physical_target,
                             session_readiness_offset_seconds=round(offset,1),
                             session_readiness_shortfall=round(max(0,target-water),2))

    def update(self,now,session,physical):
        if not aware(now) or not valid_booking(session):
            self.pending=self.before=None
            return self.last.copy()
        now=now.astimezone(timezone.utc)
        start=session.start.astimezone(timezone.utc)
        end=session.end.astimezone(timezone.utc)
        key=(session.id,start,session.target)
        if now>=end or now<start-timedelta(seconds=WINDOW_SECONDS):
            self.pending=self.before=None
            return self.last.copy()
        if key==self.completed:
            return self.last.copy()
        if key!=self.pending:
            self.pending=key
            self.before=None
        sample=self.sample(now,physical)
        if sample is not None and 0<=(start-sample[0]).total_seconds()<=WINDOW_SECONDS:
            if self.before is None or sample[0]>self.before[0]:
                self.before=sample
        if now>=start:
            if self.before is not None:
                self.finish(key,start,session.target,self.before)
            elif sample is not None and 0<(sample[0]-start).total_seconds()<=WINDOW_SECONDS:
                self.finish(key,start,session.target,sample)
            elif now>=start+timedelta(seconds=WINDOW_SECONDS):
                self.finish(key,start,session.target,None)
        return self.last.copy()
