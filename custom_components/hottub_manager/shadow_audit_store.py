"""Periodic local snapshots of completed shadow audit intervals."""
from homeassistant.helpers.storage import Store
from .shadow_audit import ShadowAudit

class ShadowAuditStore:
    def __init__(self,hass,entry_id,*,suffix="shadow_audit"):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.{suffix}")
        self.audit=ShadowAudit()
        self.last_saved=None

    async def load(self,now):
        self.audit.restore(await self.store.async_load(),now)
        self.last_saved=now

    async def observe(self,now,shadow,physical):
        self.audit.observe(now,shadow,physical)
        if self.last_saved is None or now-self.last_saved>=300 or now<self.last_saved:
            await self.store.async_save(self.audit.export())
            self.last_saved=now

    def summary(self,now):
        return self.audit.summary(now)
