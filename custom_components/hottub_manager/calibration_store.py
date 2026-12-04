"""Local bounded history with serialized persistence."""
import asyncio
from dataclasses import asdict
from homeassistant.helpers.storage import Store
from .learning import Episode,estimate

class Calibration:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.calibration")
        self.episodes=[]
        self.imported=False
        self.lock=asyncio.Lock()

    async def load(self):
        data=await self.store.async_load()
        if isinstance(data,dict):
            self.imported=data.get("imported",False) is True
            for row in data.get("episodes",[])[-400:]:
                try: self.episodes.append(Episode(**row))
                except (TypeError,ValueError): continue

    async def save_locked(self,episodes,imported):
        bounded=list(episodes)[-400:]
        await self.store.async_save({"episodes":[asdict(e) for e in bounded],"imported":imported})
        self.episodes=bounded
        self.imported=imported

    async def add(self,episode):
        async with self.lock:
            await self.save_locked(self.episodes+[episode],self.imported)

    def model(self,profile="closed"):
        return estimate(self.episodes,profile)
