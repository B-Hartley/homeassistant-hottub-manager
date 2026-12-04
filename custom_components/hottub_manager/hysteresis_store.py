"""Local persisted, bounded live transition offsets. No hardware access."""
from math import isfinite
from homeassistant.helpers.storage import Store
from .hysteresis_learning import LiveTransitions,summarize

class HysteresisStore:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.hysteresis")
        self.live=LiveTransitions()
        self.starts=[]
        self.stops=[]
    async def load(self):
        data=await self.store.async_load()
        if isinstance(data,dict):
            for key in ("starts","stops"):
                rows=data.get(key)
                if isinstance(rows,list):
                    setattr(self,key,[v for v in rows[-100:] if type(v) in (int,float) and isfinite(v) and -1<=v<=2])
    async def observe(self,observation):
        event=self.live.push(observation)
        if event is None: return
        heating,delta=event
        starts=(self.starts+[delta])[-100:] if heating else self.starts
        stops=(self.stops+[delta])[-100:] if not heating else self.stops
        await self.store.async_save({"starts":starts,"stops":stops})
        self.starts,self.stops=starts,stops
    def summary(self):
        return summarize(self.starts,self.stops)
