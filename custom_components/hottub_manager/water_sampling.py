"""Passive sampling evidence, independent of weather or learned coefficients.

Circulation is a measurement opportunity, not a probe timestamp. Unchanged
idle values cannot prove a new measurement. Never force a pump or mode change.
"""
from math import isfinite

SETTLE_SECONDS=20
COLD_SETTLE_SECONDS=300
MAX_GAP_SECONDS=90
POST_FLOW_SECONDS=60


class WaterSampling:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last=None
        self.flow_since=None
        self.last_flow=None
        self.last_sample=None
        self.post_flow_used=False

    def update(self,frame,physical,now):
        def result(status,uncertain=False):
            age=None if self.last_sample is None else round(max(0,now-self.last_sample),1)
            return {"spa_water_sampling":status,"spa_last_flow_sample_age":age,
                    "spa_sampling_uncertain":uncertain}
        if (frame is None or physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_thermal_source")!="packet"
                or physical.get("spa_target_agreement")!="match"
                or not 0<=now-frame.received<=10):
            self.reset()
            return result("unavailable")
        circ=frame.circulation
        if type(circ) is not bool:
            self.reset()
            return result("circulation_not_reported")
        water=physical.get("spa_physical_water")
        numeric=type(water) in (int,float) and isfinite(water) and 5<=water<=42
        pumps=(frame.pump1,frame.pump2)
        cold=numeric and water<28
        flowing=(circ and pumps==("Off","Off")) if cold else (circ or any(p in ("Low","High") for p in pumps))
        idle=not circ and pumps==("Off","Off") and frame.heating is False
        stamp,seq=frame.received,frame.sequence
        signature=(flowing,idle,water,frame.native_mode,circ,pumps,frame.heating,
                   physical.get("spa_physical_target"))
        previous=self.last
        if previous is not None:
            old_stamp,old_seq,old_signature,old_status,old_uncertain=previous
            if stamp==old_stamp and seq==old_seq:
                if signature==old_signature:
                    return result(old_status,old_uncertain)
                self.reset()
                return result("inconsistent_packet",numeric)
            if (not 0<stamp-old_stamp<=MAX_GAP_SECONDS or seq<=old_seq
                    or signature[3]!=old_signature[3] or signature[-1]!=old_signature[-1]
                    or (cold and (circ,pumps)!=old_signature[4:6])):
                self.reset()
                previous=None
        previous_flow=previous is not None and previous[2][0]
        previous_water=previous[2][2] if previous is not None else None
        if flowing:
            if not previous_flow or self.flow_since is None:
                self.flow_since=stamp
                # A new, unsettled burst cannot borrow a previous cycle's proof.
                self.last_flow=None
                self.post_flow_used=False
            settled=stamp-self.flow_since>=(COLD_SETTLE_SECONDS if cold else SETTLE_SECONDS)
            if settled:
                self.last_flow=stamp
            if settled and numeric:
                self.last_sample=stamp
                status,uncertain="flow_sample",False
            elif numeric:
                status,uncertain="flow_settling",True
            else:
                status,uncertain="flow_water_unknown",False
        else:
            self.flow_since=None
            if not idle:
                # Do not carry flow qualification across an unknown off state.
                self.last_flow=None
            if not numeric:
                status,uncertain="water_unknown",False
            elif (idle and not self.post_flow_used and self.last_flow is not None
                  and 0<=stamp-self.last_flow<=POST_FLOW_SECONDS
                  and water!=previous_water):
                # Some spas report the refreshed value after circulation stops.
                # A newly changed value near a known settled cycle is plausible.
                self.last_sample=stamp
                self.post_flow_used=True
                status,uncertain="post_flow_report",False
            elif idle:
                status,uncertain="idle_report_unverified",True
            else:
                status,uncertain="flow_unverified",True
        self.last=(stamp,seq,signature,status,uncertain)
        return result(status,uncertain)
