"""Local bounded history of qualified observation episodes."""
from dataclasses import asdict
from homeassistant.helpers.storage import Store
from .learning import Episode, estimate

class Calibration:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.calibration")
        self.episodes=[]

    async def load(self):
        data=await self.store.async_load()
        if isinstance(data,dict):
            for row in data.get("episodes",[])[-400:]:
                try:
                    self.episodes.append(Episode(**row))
                except (TypeError,ValueError):
                    continue

    async def add(self,episode):
        self.episodes=(self.episodes+[episode])[-400:]
        await self.store.async_save({"episodes":[asdict(e) for e in self.episodes]})

    def model(self,profile="closed"):
        return estimate(self.episodes,profile)
