"""Serialize planning-state mutations and persist before publishing."""
import asyncio
from homeassistant.helpers.storage import Store
from .session_state import State,decode,encode,apply

class SessionStore:
    def __init__(self,hass,entry_id):
        self.storage=Store(hass,1,f"hottub_manager.{entry_id}.sessions")
        self.lock=asyncio.Lock()
        self.state=State()

    async def load(self):
        async with self.lock:
            data=await self.storage.async_load()
            if data is not None:
                self.state=decode(data)
            return self.state

    async def command(self,command,now,recurring,expected_revision,**args):
        async with self.lock:
            updated=apply(self.state,command,now,recurring,expected_revision=expected_revision,**args)
            await self.storage.async_save(encode(updated))
            self.state=updated
            return updated

    async def telegram(self,recurring,event,allowed,now,zone,**preferences):
        from .telegram_dispatch import dispatch
        async with self.lock:
            updated,outcome=dispatch(self.state,recurring,event,allowed,now,zone,**preferences)
            if updated is not self.state:
                await self.storage.async_save(encode(updated))
                self.state=updated
            return outcome
