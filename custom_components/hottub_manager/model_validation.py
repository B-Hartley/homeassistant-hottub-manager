"""Prospective, non-overlapping thermal prediction checks.

Freeze the model before observing the outcome. No retroactive fit to the
same interval; no device writes. Completed windows can be persisted; partial windows reset on reload.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite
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
                    return True
                return False
        try:
            model=ThermalModel(loss,gain,1)
        except (TypeError,ValueError):
            return
        self.start=self.last=reading
        self.predicted=reading.water
        self.model=model

    def export(self):
        return {"cooling":list(self.errors[False]),"heating":list(self.errors[True])}

    def restore(self,data):
        self.clear_window()
        if not isinstance(data,dict):
            return
        for heating,label in ((False,"cooling"),(True,"heating")):
            rows=data.get(label,[])
            if isinstance(rows,list):
                self.errors[heating]=deque((v for v in rows[-100:] if type(v) in (int,float) and isfinite(v) and abs(v)<=40),maxlen=100)

    def summary(self):
        result={}
        for heating,label in ((False,"cooling"),(True,"heating")):
            errors=self.errors[heating]
            result["validation_"+label+"_count"]=len(errors)
            result["validation_"+label+"_mae"]=sum(abs(e) for e in errors)/len(errors) if errors else None
            result["validation_"+label+"_bias"]=sum(errors)/len(errors) if errors else None
        result['validation_status']='insufficient_evidence'
        if result['validation_heating_count']>=10 and result['validation_cooling_count']>=20:
            result['validation_status']='within_provisional_limits' if all(result['validation_'+m+'_mae']<.5 and abs(result['validation_'+m+'_bias'])<.25 for m in ('heating','cooling')) else 'review_model_error'
        return result
