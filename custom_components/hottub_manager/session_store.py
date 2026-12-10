"""Serialize planning-state mutations and persist before publishing."""
import asyncio
from homeassistant.helpers.storage import Store
from .session_state import State,decode,encode,apply

class SessionStore:
    def __init__(self,hass,entry_id):
        self.storage=Store(hass,1,f"hottub_manager.{entry_id}.sessions")
        self.lock=asyncio.Lock()
        self.state=State()
        self.save_uncertain=False

    async def load(self):
        async with self.lock:
            data=await self.storage.async_load()
            if data is not None:
                self.state=decode(data)
            elif self.save_uncertain or self.state.revision!=0:
                raise ValueError("Missing session history after storage change")
            self.save_uncertain=False
            return self.state

    async def _save(self,updated):
        if self.save_uncertain:
            raise RuntimeError("Session storage outcome uncertain; reload before changes")
        self.save_uncertain=True
        await self.storage.async_save(encode(updated))
        self.state=updated
        self.save_uncertain=False

    async def command(self,command,now,recurring,expected_revision,**args):
        async with self.lock:
            if self.save_uncertain:
                raise RuntimeError("Session storage outcome uncertain; reload before changes")
            updated=apply(self.state,command,now,recurring,expected_revision=expected_revision,**args)
            await self._save(updated)
            return updated

    async def telegram(self,recurring,event,allowed,now,zone,**preferences):
        from .telegram_dispatch import dispatch
        async with self.lock:
            if self.save_uncertain:
                raise RuntimeError("Session storage outcome uncertain; reload before changes")
            updated,outcome=dispatch(self.state,recurring,event,allowed,now,zone,**preferences)
            if updated is not self.state:
                await self._save(updated)
            return outcome
