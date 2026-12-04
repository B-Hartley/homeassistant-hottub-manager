"""Resolve an optional upstream snapshot provider from the loaded entry."""
from homeassistant.helpers import entity_registry as er
from homeassistant.config_entries import ConfigEntryState
from .spa_frames import provider

def create_frame_provider(hass,entity_id):
    registry=er.async_get(hass)
    def resolve():
        entity=registry.async_get(entity_id)
        if entity is None or entity.platform!="spaclient" or not entity_id.startswith("climate."):
            return None
        entry=hass.config_entries.async_get_entry(entity.config_entry_id)
        if entry is None or entry.state!=ConfigEntryState.LOADED:
            return None
        try:
            from custom_components.spaclient.const import SPA
        except ImportError:
            return None
        return hass.data.get("spaclient",{}).get(entry.entry_id,{}).get(SPA)
    return provider(resolve)
