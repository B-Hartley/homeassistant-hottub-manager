"""Local HA usage history; never persists raw sensor streams."""
from dataclasses import asdict
from homeassistant.helpers.storage import Store
from .usage_history import Usage,summarize

class UsageStore:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.usage")
        self.records=[]

    async def load(self):
        raw=await self.store.async_load()
        if isinstance(raw,dict):
            for row in raw.get("records",[])[-500:]:
                try: self.records.append(Usage(**row))
                except (TypeError,ValueError): continue

    async def add(self,record):
        if record in self.records: return
        rows=(self.records+[record])[-500:]
        await self.store.async_save({"records":[asdict(r) for r in rows]})
        self.records=rows

    def summary(self,now,zone):
        return summarize(self.records,now,zone)
