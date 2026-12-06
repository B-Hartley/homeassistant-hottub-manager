"""Bounded read-only comparison of shadow decisions with actual setpoints."""
from collections import deque
from dataclasses import dataclass,asdict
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

    def export(self):
        return [asdict(row) for row in self.intervals]

    def restore(self,rows,now):
        self.previous=None
        self.intervals.clear()
        if not isinstance(rows,list):
            return
        for raw in rows[-3000:]:
            try:
                row=Interval(**raw)
                if not all(type(v) in (int,float) and isfinite(v) for v in (row.end,row.seconds)):
                    continue
                if not now-86400<row.end<=now or not 0<row.seconds<=90:
                    continue
                if row.comparison not in ("match","would_change","withheld") or not isinstance(row.reason,str) or len(row.reason)>200:
                    continue
                if row.comparison=="withheld":
                    if row.difference is not None: continue
                elif type(row.difference) not in (int,float) or not isfinite(row.difference) or abs(row.difference)>40:
                    continue
                if self.intervals and row.end-row.seconds<self.intervals[-1].end-1e-6:
                    continue
                self.intervals.append(row)
            except (TypeError,ValueError):
                continue

    def summary(self,now):
        totals={"match":0.0,"would_change":0.0,"withheld":0.0}
        reasons={}
        withheld_reasons={}
        weighted=0.0
        largest=0.0
        for row in self.intervals:
            seconds=max(0,min(row.seconds,row.end-(now-86400)))
            totals[row.comparison]+=seconds
            if row.comparison!="match":
                reasons[row.reason]=reasons.get(row.reason,0)+seconds
            if row.comparison=="withheld" and seconds:
                withheld_reasons[row.reason]=withheld_reasons.get(row.reason,0)+seconds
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
                "shadow_withheld_reasons":{k:round(v/60,2) for k,v in sorted(withheld_reasons.items(),key=lambda pair:(-pair[1],pair[0]))},
                "shadow_top_reason":max(reasons,key=reasons.get) if reasons else None}
