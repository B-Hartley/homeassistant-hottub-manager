"""Persist separate, non-overlapping validation cohorts without erasing history."""
from homeassistant.helpers.storage import Store
from .model_validation import Validator

class ValidationStore:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.validation")
        self.packet_store=Store(hass,1,f"hottub_manager.{entry_id}.validation.packet")
        self.validator=Validator()
        self.packet=Validator()
        self.source="legacy_entity"

    async def load(self):
        self.validator.restore(await self.store.async_load())
        raw=await self.packet_store.async_load()
        self.packet.restore(raw)
        if isinstance(raw,dict):
            self.source="packet"

    async def observe(self,reading,loss=None,gain=None,*,source="legacy_entity",allow_unmeasured_cooling=False):
        if source not in ("legacy_entity","packet") or source!=self.source:
            self.validator.clear_window()
            self.packet.clear_window()
        if source not in ("legacy_entity","packet"):
            return
        self.source=source
        current=self.packet if source=="packet" else self.validator
        if current.observe(reading,loss,gain,allow_unmeasured_cooling=source=="packet" and allow_unmeasured_cooling):
            # A rollback can continue writing the original file without
            # erasing packet history saved in a separate storage key.
            await (self.packet_store if source=="packet" else self.store).async_save(current.export())

    def summary(self):
        current=self.packet if self.source=="packet" else self.validator
        legacy=self.validator.summary()
        return {**current.summary(),"validation_source":self.source,
                "legacy_validation_heating_count":legacy["validation_heating_count"],
                "legacy_validation_cooling_count":legacy["validation_cooling_count"],
                "legacy_validation_heating_mae":legacy["validation_heating_mae"],
                "legacy_validation_cooling_mae":legacy["validation_cooling_mae"]}
