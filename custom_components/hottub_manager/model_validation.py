"""Prospective, non-overlapping thermal prediction checks.

Freeze the model before observing the outcome. Cooling may span unmeasured
water intervals only with explicitly qualified, continuous condition evidence.
No predicted temperature is ever substituted for an observed endpoint.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite
from .thermal import ThermalModel

MAX_COOLING_WINDOW=9000
MIN_WINDOW=1800
MAX_GAP=90

@dataclass(frozen=True)
class Reading:
    timestamp: float
    water: float | None
    ambient: float
    heating: bool
    target: float | None = None
    sequence: int | None = None

def numeric(v):
    return type(v) in (int,float) and isfinite(v)

class Validator:
    def __init__(self):
        self.clear_window()
        self.errors={False:deque(maxlen=100),True:deque(maxlen=100)}
        self.cooling_endpoint_flags=deque(maxlen=100)

    def clear_window(self):
        self.start=self.last=self.predicted=self.model=self.last_numeric=None
        self.endpoint_mode=False
        self.used_unmeasured=False

    def observe(self,reading,loss=None,gain=None,*,allow_unmeasured_cooling=False):
        if (reading is None or type(reading.heating) is not bool or
                not all(numeric(v) for v in (reading.timestamp,reading.ambient)) or
                (reading.water is not None and not numeric(reading.water))):
            self.clear_window()
            return
        endpoint_mode=(allow_unmeasured_cooling is True and reading.heating is False
                       and numeric(reading.target) and type(reading.sequence) is int
                       and reading.sequence>=1)
        if reading.water is None and not endpoint_mode:
            self.clear_window()
            return
        if self.start is not None:
            # Re-reading a still-fresh packet does not create another observation.
            if reading==self.last and endpoint_mode==self.endpoint_mode:
                return False
            dt=reading.timestamp-self.last.timestamp
            last_numeric=self.last_numeric
            numeric_gap=reading.timestamp-last_numeric.timestamp
            abrupt=(reading.water is not None and abs(reading.water-last_numeric.water)>=1
                    and (not endpoint_mode or numeric_gap<=300))
            if (not 0<dt<=MAX_GAP or reading.heating!=self.start.heating or
                    abs(reading.ambient-self.start.ambient)>1 or abrupt or
                    endpoint_mode!=self.endpoint_mode or
                    (endpoint_mode and (reading.target!=self.start.target or
                        reading.sequence<=self.last.sequence or
                        reading.timestamp-self.start.timestamp>MAX_COOLING_WINDOW))):
                self.clear_window()
            else:
                self.predicted=self.model.temperature(self.predicted,self.last.ambient,dt/3600,int(self.start.heating))
                self.last=reading
                if reading.water is None:
                    self.used_unmeasured=True
                    return False
                self.last_numeric=reading
                if reading.timestamp-self.start.timestamp>=MIN_WINDOW:
                    self.errors[reading.heating].append(reading.water-self.predicted)
                    if not reading.heating:
                        self.cooling_endpoint_flags.append(self.used_unmeasured)
                    self.clear_window()
                    return True
                return False
        # Missing or unqualified water can carry conditions forward but never
        # start or complete a prospective window.
        if reading.water is None:
            return
        try:
            model=ThermalModel(loss,gain,1)
        except (TypeError,ValueError):
            return
        self.start=self.last=self.last_numeric=reading
        self.predicted=reading.water
        self.model=model
        self.endpoint_mode=endpoint_mode

    def export(self):
        return {"cooling":list(self.errors[False]),"heating":list(self.errors[True]),
                "cooling_endpoint_flags":list(self.cooling_endpoint_flags)}

    def restore(self,data):
        self.clear_window()
        if not isinstance(data,dict):
            return
        for heating,label in ((False,"cooling"),(True,"heating")):
            rows=data.get(label,[])
            if isinstance(rows,list):
                flags=data.get("cooling_endpoint_flags") if not heating else None
                pairs=[(v,flags[i] is True if isinstance(flags,list) and len(flags)==len(rows) else False)
                       for i,v in enumerate(rows) if type(v) in (int,float) and isfinite(v) and abs(v)<=40][-100:]
                self.errors[heating]=deque((v for v,_ in pairs),maxlen=100)
                if not heating:
                    self.cooling_endpoint_flags=deque((flag for _,flag in pairs),maxlen=100)

    def summary(self):
        result={}
        for heating,label in ((False,"cooling"),(True,"heating")):
            errors=self.errors[heating]
            result["validation_"+label+"_count"]=len(errors)
            result["validation_"+label+"_mae"]=sum(abs(e) for e in errors)/len(errors) if errors else None
            result["validation_"+label+"_bias"]=sum(errors)/len(errors) if errors else None
        result["validation_cooling_endpoint_count"]=sum(self.cooling_endpoint_flags)
        result['validation_status']='insufficient_evidence'
        if result['validation_heating_count']>=10 and result['validation_cooling_count']>=20:
            result['validation_status']='within_provisional_limits' if all(result['validation_'+m+'_mae']<.5 and abs(result['validation_'+m+'_bias'])<.25 for m in ('heating','cooling')) else 'review_model_error'
        return result
