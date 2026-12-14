"""Bounded, circulation-anchored cooling estimates for display/planning only.

A circulating numeric packet is a plausible measurement opportunity, not a
firmware probe timestamp. Never use these estimates as physical evidence,
training observations, thermostat acknowledgements or write authority.
"""
from math import exp,isfinite
from statistics import mean

MAX_AGE=9000
MAX_GAP=90
SETTLE=20
MIN_COMPARISON_AGE=1800

def number(value,lo,hi):
    return type(value) in (float,int) and isfinite(value) and lo<=value<=hi

class CoolingEstimate:
    def __init__(self):
        self.errors=[]
        self.anchor=None
        self.anchor_loss_count=0
        self.last_anchor_loss_reason=None
        self.reset("startup")

    def _discard_anchor(self,reason):
        self.last_reset_reason=reason
        if self.anchor is not None:
            self.anchor_loss_count+=1
            self.last_anchor_loss_reason=reason
        self.anchor=None
        self.estimate=None

    def reset(self,reason="explicit_reset"):
        self._discard_anchor(reason)
        self.last=None
        self.circulation_since=None
        self.last_output=None
        self.last_anchor_water=None

    def result(self,status,source=None,now=None,*,may_be_held=False):
        result={"cooling_estimate_status":status,"cooling_estimate_source":source,
                "estimated_water":None,"estimated_water_low":None,"estimated_water_high":None,
                "estimated_water_age":None,"spa_water_report_may_be_held":may_be_held,
                "cooling_last_reset_reason":self.last_reset_reason,
                "cooling_last_anchor_loss_reason":self.last_anchor_loss_reason,
                "cooling_anchor_loss_count":self.anchor_loss_count,
                "cooling_estimate_checks":len(self.errors),
                "cooling_estimate_mae":round(mean(abs(e) for e in self.errors),3) if self.errors else None}
        if status!="estimated" or self.anchor is None:
            self.last_output=result.copy()
            return result
        age=now-self.anchor[0]
        # Engineering allowance for half-degree reporting, incomplete mixing
        # and uncertain cooling. Not a calibrated confidence interval.
        margin=.5+max(.25*age/3600,abs(self.estimate-self.anchor[1])*.5)
        result.update(estimated_water=round(self.estimate,2),
                      estimated_water_low=round(self.estimate-margin,2),
                      estimated_water_high=round(self.estimate+margin,2),
                      estimated_water_age=round(age,1),
                      spa_water_report_may_be_held=may_be_held)
        self.last_output=result.copy()
        return result

    def update(self,now,frame,physical,signals,ambient,model):
        packet_circ=getattr(frame,"circulation",None)
        circulation=packet_circ if type(packet_circ) is bool else signals.circulation
        source="packet_circulation" if type(packet_circ) is bool else "mapped_circulation"
        loss=model.get("loss")
        if (frame is None or physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_target_agreement")!="match"
                or physical.get("spa_thermal_source")!="packet"
                or physical.get("spa_native_mode")!="ready"
                or not number(now,0,1e15) or not number(frame.received,0,now)
                or not 0<=now-frame.received<=10
                or type(frame.sequence) is not int or frame.sequence<1
                or not number(physical.get("spa_physical_target"),28,40)):
            reason=("physical_packet_unavailable" if frame is None or physical.get("spa_status")!="fresh_high_range"
                    else "setpoint_disagreement" if physical.get("spa_target_agreement")!="match"
                    else "packet_source_unverified" if physical.get("spa_thermal_source")!="packet"
                    else "ready_mode_unverified" if physical.get("spa_native_mode")!="ready"
                    else "packet_evidence_invalid")
            self.reset(reason)
            return self.result("source_unverified")
        if (type(circulation) is not bool or signals.lid!="closed"
                or signals.people is not False or signals.jets is not False
                or physical.get("spa_physical_pump1")!="Off"
                or physical.get("spa_physical_pump2")!="Off"
                or physical.get("spa_physical_heating") is not False):
            reason=("circulation_unverified" if type(circulation) is not bool
                    else "lid_not_confirmed_closed" if signals.lid!="closed"
                    else "occupancy_not_confirmed_clear" if signals.people is not False
                    else "jets_not_confirmed_off" if signals.jets is not False
                        or physical.get("spa_physical_pump1")!="Off"
                        or physical.get("spa_physical_pump2")!="Off"
                    else "heater_not_confirmed_off")
            self.reset(reason)
            return self.result("conditions_changed",source)
        if (not number(ambient,-30,45) or not number(loss,.0001,.2)
                or type(model.get("cooling_count")) is not int or model["cooling_count"]<3):
            self.reset("ambient_or_model_unavailable")
            return self.result("cooling_model_unavailable",source)
        target=physical["spa_physical_target"]
        stamp=frame.received
        water=physical.get("spa_physical_water")
        if self.last is not None:
            previous,sequence,last_ambient,last_target,last_circ,last_source,last_water=self.last
            if stamp==previous and frame.sequence==sequence:
                # UI/session refreshes can reread a still-fresh physical frame.
                # Do not integrate twice, renew an anchor, or count a comparison.
                # Inconsistent values or changed mapped signals break continuity.
                if (target==last_target and source==last_source and circulation==last_circ
                        and water==last_water and self.last_output is not None):
                    return self.last_output.copy()
                self.reset("inconsistent_duplicate_packet")
                return self.result("source_unverified",source)
            if (not 0<stamp-previous<=MAX_GAP or frame.sequence<=sequence
                    or target!=last_target or source!=last_source):
                reason=("packet_continuity_lost" if not 0<stamp-previous<=MAX_GAP or frame.sequence<=sequence
                        else "setpoint_changed" if target!=last_target
                        else "circulation_source_changed")
                self.reset(reason)
            elif self.anchor is not None:
                if stamp-self.anchor[0]>MAX_AGE:
                    self._discard_anchor("anchor_expired")
                else:
                    k=self.anchor[2]
                    midpoint=(ambient+last_ambient)/2
                    self.estimate=midpoint+(self.estimate-midpoint)*exp(-k*(stamp-previous)/3600)
        # The packet sampler is the common qualification source when available.
        # Older mapped-circulation callers retain their existing fallback.
        sampling=physical.get("spa_water_sampling") if type(packet_circ) is bool else None
        previous_circ=self.last[4] if self.last is not None else None
        previous_stamp=self.last[0] if self.last is not None else None
        self.last=(stamp,frame.sequence,ambient,target,circulation,source,water)
        if circulation:
            if previous_circ is not True or self.circulation_since is None:
                self.circulation_since=stamp
            water=physical.get("spa_physical_water")
            qualified=(sampling=="flow_sample" if sampling is not None
                       else stamp-self.circulation_since>=SETTLE)
            if qualified and number(water,28,40):
                if self.anchor is not None and stamp-self.anchor[0]>=MIN_COMPARISON_AGE:
                    self.errors=(self.errors+[water-self.estimate])[-40:]
                self.anchor=(stamp,water,loss)
                self.last_anchor_water=water
                self.estimate=water
                return self.result("circulation_sample",source)
            return self.result("waiting_for_circulation_sample",source)
        # The numeric report can arrive in the first off packet after a
        # settled circulation cycle. Accept that one transition, but never
        # extend an existing anchor with repeated unchanged idle reports.
        water=physical.get("spa_physical_water")
        qualified=(sampling=="post_flow_report" if sampling is not None else
                   previous_circ is True and self.circulation_since is not None
                   and previous_stamp-self.circulation_since>=SETTLE
                   and (self.anchor is None or self.anchor[0]<self.circulation_since
                        or water!=self.anchor[1]))
        if qualified and number(water,28,40):
            if self.anchor is not None and stamp-self.anchor[0]>=MIN_COMPARISON_AGE:
                self.errors=(self.errors+[water-self.estimate])[-40:]
            self.anchor=(stamp,water,loss)
            self.last_anchor_water=water
            self.estimate=water
        self.circulation_since=None
        if self.anchor is None:
            held=number(water,28,40) and water==self.last_anchor_water
            return self.result("waiting_for_circulation_sample",source,may_be_held=held)
        age=stamp-self.anchor[0]
        if not 0<=age<=MAX_AGE or not number(self.estimate,28,40):
            self._discard_anchor("estimate_expired")
            return self.result("estimate_expired",source,may_be_held=number(water,28,40) and water==self.last_anchor_water)
        water=physical.get("spa_physical_water")
        if number(water,28,40) and abs(water-self.estimate)>1.5:
            self._discard_anchor("unexpected_temperature_change")
            return self.result("unexpected_temperature_change",source)
        # An unchanged idle report may be retained by the spa controller.
        # Equality alone is not proof of staleness; quantization can also explain it.
        held=age>0 and number(water,28,40) and water==self.anchor[1]
        return self.result("estimated",source,stamp,may_be_held=held)
