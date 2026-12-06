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
        self.command_starts=0
        self.command_stops=0
    async def load(self):
        data=await self.store.async_load()
        if isinstance(data,dict):
            for key in ("command_starts","command_stops"):
                value=data.get(key,0)
                if type(value) is int and 0<=value<=1000000:
                    setattr(self,key,value)
            for key in ("starts","stops"):
                rows=data.get(key)
                if isinstance(rows,list):
                    setattr(self,key,[v for v in rows[-100:] if type(v) in (int,float) and isfinite(v) and -1<=v<=2])
    async def observe(self,observation):
        event=self.live.push(observation)
        command=self.live.command_transition
        if event is None and command is None: return
        starts,stops=self.starts,self.stops
        if event is not None:
            heating,delta=event
            starts=(starts+[delta])[-100:] if heating else starts
            stops=(stops+[delta])[-100:] if not heating else stops
        cs=min(1000000,self.command_starts+int(command=="start"))
        ce=min(1000000,self.command_stops+int(command=="stop"))
        await self.store.async_save({"starts":starts,"stops":stops,"command_starts":cs,"command_stops":ce})
        self.starts,self.stops=starts,stops
        self.command_starts,self.command_stops=cs,ce
    def summary(self):
        return {**summarize(self.starts,self.stops),"hysteresis_command_start_count":self.command_starts,"hysteresis_command_stop_count":self.command_stops}
