"""Read-only observation following a completed same-setpoint experiment.

Times are relative to the completion of the unchanged-setpoint readback,
not the transmission or the actual start of circulation. No causal claim.
Never requests a command, changes authority, or replays a trial.
"""
from datetime import timezone
from .target_program import number,setpoint
from .tariff_windows import aware

WINDOW=120
MAX_GAP=20
# A typical short circulation cycle lasts about a minute. Allow sampling
# at either edge, but do not declare a refresh from its early numeric report.
MIN_OBSERVED_FLOW=55


class ProbeObservation:
    def __init__(self):
        self.started=None
        self.last=None
        self.result={"measurement_observation_status":"not_tested"}

    def begin(self,now,wall,target):
        if not number(now,0,1e12) or not aware(wall) or not setpoint(target):
            return
        self.started=now
        self.last=None
        self.cycle_start=None
        self.cycle_span=0
        self.result={"measurement_observation_status":"observing",
                     "measurement_observation_at":wall.astimezone(timezone.utc),
                     "measurement_observation_target":target,
                     "measurement_observation_flow_seconds":None,
                     "measurement_observation_flow_span_seconds":None,
                     "measurement_observation_water":None,
                     "measurement_observation_sample_seconds":None,
                     "measurement_observation_heating_seen":False}

    def finish(self,status):
        self.result["measurement_observation_status"]=status
        self.started=self.last=None

    def interrupt(self):
        if self.started is not None:
            self.finish("observation_interrupted")

    def summary(self,now):
        if self.started is not None:
            if not number(now,self.started,1e12):
                self.interrupt()
            else:
                reference=self.started if self.last is None else self.last[0]
                end=self.started+WINDOW
                if min(now,end)-reference>MAX_GAP:
                    self.interrupt()
                elif now>=end:
                    self.finish("circulation_only" if self.result["measurement_observation_flow_seconds"] is not None
                                else "no_circulation_observed")
        return self.result.copy()

    def observe(self,now,frame,physical,*,quiet):
        if self.started is None:
            return
        if not number(now,self.started,1e12):
            self.interrupt()
            return
        if now>self.started+WINDOW:
            self.summary(now)
            return
        if (quiet is not True or frame is None
                or physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_thermal_source")!="packet"
                or physical.get("spa_native_mode")!="ready"
                or physical.get("spa_target_agreement")!="match"
                or physical.get("spa_physical_target")!=self.result["measurement_observation_target"]
                or physical.get("spa_physical_pump1")!="Off"
                or physical.get("spa_physical_pump2")!="Off"
                or type(physical.get("spa_circulation")) is not bool
                or type(physical.get("spa_physical_heating")) is not bool
                or type(frame.sequence) is not int
                or not number(frame.received,now-10,now)):
            self.interrupt()
            return
        stamp,seq=frame.received,frame.sequence
        if stamp<=self.started:
            self.summary(now)
            return
        if self.last is not None:
            old_stamp,old_seq=self.last
            if (stamp,seq)==self.last:
                self.summary(now)
                return
            if stamp<=old_stamp or seq<=old_seq:
                self.interrupt()
                return
        reference=self.started if self.last is None else self.last[0]
        if stamp-reference>MAX_GAP:
            self.interrupt()
            return
        self.last=(stamp,seq)
        elapsed=round(stamp-self.started,1)
        if physical["spa_physical_heating"] is True:
            self.result["measurement_observation_heating_seen"]=True
        flowing=physical["spa_circulation"]
        if flowing:
            if self.result["measurement_observation_flow_seconds"] is None:
                self.result["measurement_observation_flow_seconds"]=elapsed
            if self.cycle_start is None:
                self.cycle_start=stamp
                self.cycle_span=0
            else:
                self.cycle_span=stamp-self.cycle_start
            longest=self.result["measurement_observation_flow_span_seconds"]
            self.result["measurement_observation_flow_span_seconds"]=round(max(longest or 0,self.cycle_span),1)
        else:
            self.cycle_start=None
        water=physical.get("spa_physical_water")
        expected_status="flow_sample" if flowing else "post_flow_report"
        if (self.cycle_span>=MIN_OBSERVED_FLOW
                and physical.get("spa_water_sampling")==expected_status
                and physical.get("spa_sampling_uncertain") is False
                and physical.get("spa_water_report_may_be_held") is False
                and number(water,20,42)):
            self.result["measurement_observation_water"]=water
            self.result["measurement_observation_sample_seconds"]=elapsed
            self.finish("qualified_report_observed")
        else:
            self.summary(now)
