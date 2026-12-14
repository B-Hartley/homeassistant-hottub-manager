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
CONTEXT_SECONDS=5400


class SessionReadiness:
    def __init__(self):
        self.pending=None
        self.pending_end=None
        self.pending_active=False
        self.before=None
        self.after=None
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

    def clear_pending(self):
        self.pending=self.before=self.after=self.pending_end=None
        self.pending_active=False

    def observe(self,now,physical):
        """Keep qualified passive reports for the pending booking only."""
        if self.pending is None or not aware(now):
            return
        _,start,_=self.pending
        now=now.astimezone(timezone.utc)
        if now<start-timedelta(seconds=CONTEXT_SECONDS) or now>start+timedelta(seconds=WINDOW_SECONDS+10):
            return
        sample=self.sample(now,physical)
        if sample is None or sample[0]>=self.pending_end:
            return
        offset=(sample[0]-start).total_seconds()
        if -CONTEXT_SECONDS<=offset<=0:
            if self.before is None or sample[0]>self.before[0]:
                self.before=sample
        elif 0<offset<=WINDOW_SECONDS:
            if self.after is None or sample[0]<self.after[0]:
                self.after=sample

    def finish(self,key,start,target,sample):
        self.completed=key
        before=self.before
        self.clear_pending()
        self.last={"session_readiness_status":"no_qualified_sample",
                   "session_readiness_start":start,"session_readiness_target":target,
                   "session_readiness_water":None,"session_readiness_sample_at":None,
                   "session_readiness_setpoint":None,"session_readiness_offset_seconds":None,
                   "session_readiness_shortfall":None,
                   "session_readiness_prior_water":None,"session_readiness_prior_at":None,
                   "session_readiness_prior_offset_seconds":None}
        if before is not None and (start-before[0]).total_seconds()>WINDOW_SECONDS:
            stamp,water,_=before
            self.last.update(session_readiness_prior_water=water,
                             session_readiness_prior_at=stamp,
                             session_readiness_prior_offset_seconds=round((stamp-start).total_seconds(),1))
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
        if not aware(now):
            self.clear_pending()
            return self.last.copy()
        now=now.astimezone(timezone.utc)
        valid=valid_booking(session)
        start=session.start.astimezone(timezone.utc) if valid else None
        end=session.end.astimezone(timezone.utc) if valid else None
        key=(session.id,start,session.target) if valid else None
        # The effective schedule drops expired bookings before this audit sees
        # them. Finalize an already observed active booking at its known end,
        # including a five-minute booking that had no near-start report.
        # Do not infer an active booking from a cancelled or unseen one.
        if (self.pending_active and now>=self.pending_end
                and (key!=self.pending or now>=end)):
            pending=self.pending
            before=self.before
            sample=(before if before is not None
                    and (pending[1]-before[0]).total_seconds()<=WINDOW_SECONDS else self.after)
            self.finish(pending,pending[1],pending[2],sample)
        if not valid:
            self.clear_pending()
            return self.last.copy()
        if now>=end or now<start-timedelta(seconds=CONTEXT_SECONDS):
            self.clear_pending()
            return self.last.copy()
        if key==self.completed:
            self.clear_pending()
            return self.last.copy()
        if key!=self.pending:
            self.clear_pending()
            self.pending=key
        self.pending_end=end
        self.observe(now,physical)
        if now>=start:
            self.pending_active=True
            if self.before is not None and (start-self.before[0]).total_seconds()<=WINDOW_SECONDS:
                self.finish(key,start,session.target,self.before)
            elif self.after is not None and self.after[0]<=now:
                self.finish(key,start,session.target,self.after)
            elif now>=start+timedelta(seconds=WINDOW_SECONDS):
                self.finish(key,start,session.target,None)
        return self.last.copy()
