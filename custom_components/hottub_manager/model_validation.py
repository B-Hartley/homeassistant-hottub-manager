"""Prospective, non-overlapping thermal prediction checks.

Freeze the model before observing the outcome. No retroactive fit to the
same interval; no device writes. Runtime-only evidence resets on reload.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite,sqrt
from .thermal import ThermalModel

@dataclass(frozen=True)
class Reading:
    timestamp: float
    water: float
    ambient: float
    heating: bool

class Validator:
    def __init__(self):
        self.start=None
        self.last=None
        self.predicted=None
        self.model=None
        self.errors={False:deque(maxlen=100),True:deque(maxlen=100)}

    def clear_window(self):
        self.start=self.last=self.predicted=self.model=None

    def observe(self,reading,loss=None,gain=None):
        if (reading is None or type(reading.heating) is not bool or
                not all(isfinite(v) for v in (reading.timestamp,reading.water,reading.ambient))):
            self.clear_window()
            return
        if self.start is not None:
            dt=reading.timestamp-self.last.timestamp
            if (not 0<dt<=90 or reading.heating!=self.start.heating or
                    abs(reading.ambient-self.start.ambient)>1 or
                    abs(reading.water-self.last.water)>=1):
                self.clear_window()
            else:
                self.predicted=self.model.temperature(self.predicted,self.last.ambient,dt/3600,int(self.start.heating))
                self.last=reading
                if reading.timestamp-self.start.timestamp>=1800:
                    self.errors[reading.heating].append(reading.water-self.predicted)
                    self.clear_window()
                return
        try:
            model=ThermalModel(loss,gain,1)
        except (TypeError,ValueError):
            return
        self.start=self.last=reading
        self.predicted=reading.water
        self.model=model

    def summary(self):
        result={}
        for heating,label in ((False,"cooling"),(True,"heating")):
            errors=self.errors[heating]
            result["validation_"+label+"_count"]=len(errors)
            result["validation_"+label+"_mae"]=sum(abs(e) for e in errors)/len(errors) if errors else None
            result["validation_"+label+"_bias"]=sum(errors)/len(errors) if errors else None
        return result
