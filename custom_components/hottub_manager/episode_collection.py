"""Conservative non-overlapping thermal episodes from timestamped samples."""
from dataclasses import dataclass
from math import isfinite
from .learning import Episode

@dataclass(frozen=True)
class Sample:
    timestamp: float
    water: float
    ambient: float
    heating: bool
    profile: str

class Collector:
    def __init__(self):
        self.samples=[]
        self.recent=[]
        self.quarantine_until=None
        self.disturbances=0

    def reset(self):
        self.samples=[]
        self.recent=[]
        self.quarantine_until=None
        self.disturbances=0

    def push(self,s):
        if s is None or not all(isfinite(v) for v in (s.timestamp,s.water,s.ambient)) or type(s.heating) is not bool or s.profile not in ("closed","half_open_no_jets","open_no_jets","open_with_jets"):
            self.samples=[]
            self.recent=[]
            return None
        # Compare across a five-minute window rather than interpreting a
        # half-degree quantization step as a refill. Detect both directions.
        if self.recent and not 0<s.timestamp-self.recent[-1].timestamp<=90:
            self.recent=[]
        self.recent=[v for v in self.recent if 0<s.timestamp-v.timestamp<=300]
        if any(abs(s.water-v.water)>=1 for v in self.recent):
            self.disturbances+=1
            self.quarantine_until=s.timestamp+1800
            self.samples=[]
            self.recent=[s]
            return None
        self.recent.append(s)
        if self.quarantine_until is not None and s.timestamp<self.quarantine_until:
            self.samples=[]
            return None
        if self.samples:
            first,last=self.samples[0],self.samples[-1]
            if not 0<s.timestamp-last.timestamp<=90 or s.heating!=first.heating or s.profile!=first.profile or abs(s.ambient-first.ambient)>1:
                self.samples=[]
        self.samples.append(s)
        first=self.samples[0]
        hours=(s.timestamp-first.timestamp)/3600
        if hours>=4 or (hours>=.25 and abs(s.water-first.water)>=1):
            episode=Episode(first.water,s.water,sum(v.ambient for v in self.samples)/len(self.samples),hours,s.heating,s.profile)
            self.samples=[]
            return episode
        return None
