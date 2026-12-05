"""Conservative physical setpoint change diagnostics, no session mutations."""
from math import isfinite
from .gestures import gesture

class GestureObservation:
    def __init__(self):
        self.previous=None

    def update(self,now,physical,*,finish_threshold=35.5):
        target=physical.get("spa_physical_target")
        if (physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_target_agreement")!="match"
                or type(target) not in (int,float) or not isfinite(target)):
            self.previous=None
            return "unverified_readback"
        prior=self.previous
        self.previous=(now,target)
        if prior is None or not 0<now-prior[0]<=90:
            return "baseline"
        if prior[1]==target:
            return "unchanged"
        # A candidate describes what this change would mean IF independently
        # attributed to a person. It is never evidence of manual origin.
        candidate=gesture(prior[1],target,now,origin="verified_external",finish_threshold=finish_threshold)
        return "unattributed_"+(candidate or "setpoint_change")
