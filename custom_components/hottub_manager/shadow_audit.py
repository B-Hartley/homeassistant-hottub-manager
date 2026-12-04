"""Bounded read-only comparison of shadow decisions with actual setpoints."""
from collections import deque
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Interval:
    end: float
    seconds: float
    comparison: str
    reason: str
    difference: float|None

class ShadowAudit:
    def __init__(self):
        self.previous=None
        self.intervals=deque(maxlen=3000)

    def observe(self,now,shadow,physical):
        current=physical.get("spa_physical_target")
        comparison=shadow.comparison
        difference=None
        if comparison in ("match","would_change") and all(type(v) in (int,float) and isfinite(v) for v in (current,shadow.target)):
            difference=shadow.target-current
        else:
            comparison="withheld"
        if self.previous is not None:
            timestamp,old_comparison,reason,old_difference=self.previous
            dt=now-timestamp
            if 0<dt<=90:
                self.intervals.append(Interval(now,dt,old_comparison,reason,old_difference))
        self.previous=(now,comparison,shadow.reason,difference)
        while self.intervals and self.intervals[0].end<=now-86400:
            self.intervals.popleft()

    def summary(self,now):
        totals={"match":0.0,"would_change":0.0,"withheld":0.0}
        reasons={}
        weighted=0.0
        largest=0.0
        for row in self.intervals:
            seconds=max(0,min(row.seconds,row.end-(now-86400)))
            totals[row.comparison]+=seconds
            if row.comparison!="match":
                reasons[row.reason]=reasons.get(row.reason,0)+seconds
            if row.difference is not None and seconds:
                weighted+=abs(row.difference)*seconds
                largest=max(largest,abs(row.difference))
        comparable=totals["match"]+totals["would_change"]
        return {"shadow_audit_minutes":round(sum(totals.values())/60,1),
                "shadow_match_minutes":round(totals["match"]/60,1),
                "shadow_change_minutes":round(totals["would_change"]/60,1),
                "shadow_withheld_minutes":round(totals["withheld"]/60,1),
                "shadow_mean_difference":round(weighted/comparable,2) if comparable else None,
                "shadow_max_difference":largest if comparable else None,
                "shadow_top_reason":max(reasons,key=reasons.get) if reasons else None}
