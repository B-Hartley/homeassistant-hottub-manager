"""Persist completed prospective validation windows locally."""
from homeassistant.helpers.storage import Store
from .model_validation import Validator

class ValidationStore:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.validation")
        self.validator=Validator()

    async def load(self):
        self.validator.restore(await self.store.async_load())

    async def observe(self,reading,loss=None,gain=None):
        if self.validator.observe(reading,loss,gain):
            await self.store.async_save(self.validator.export())

    def summary(self):
        return self.validator.summary()
