"""Conservative origin inference for a future exclusive-writer controller.

A physical packet does not identify a person. Only uninterrupted verified
observations outside known automated writes may be eligible for inference.
This module does not authorize session mutations or hardware writes.
"""
from math import isfinite

class ManualAttribution:
    def __init__(self):
        self.previous=None

    def observe(self,now,target,*,verified,exclusive_writer,pending,own_write):
        # Unknown evidence is never equivalent to a negative.
        if (verified is not True or exclusive_writer is not True
                or pending is not False or own_write not in ("none","acknowledged")
                or type(now) not in (int,float) or not isfinite(now)
                or type(target) not in (int,float) or not isfinite(target)
                or not 28<=target<=40 or abs(target*2-round(target*2))>1e-8):
            self.previous=None
            return "unknown"
        prior=self.previous
        self.previous=(now,target)
        # An acknowledged own command establishes a new baseline, not a gesture.
        if own_write=="acknowledged":
            return "own_write"
        if prior is None or not 0<now-prior[0]<=90:
            return "baseline"
        if target==prior[1]:
            return "unchanged"
        return "external_candidate"
