"""Resolve the read-only observer snapshot from the currently loaded entry."""
from homeassistant.helpers import entity_registry as er
from homeassistant.config_entries import ConfigEntryState
from .spa_frames import provider

def create_frame_provider(hass,entity_id,*,follow_replacements=True):
    registry=er.async_get(hass)
    source_entry_id=None
    def resolve():
        nonlocal source_entry_id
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
        if source_entry_id is not None and entry.entry_id!=source_entry_id:
            # An entity rebound to another integration entry is a source change,
            # not a reload of the configured spa. Require manager reconfiguration.
            return None
        client=hass.data.get("spaclient",{}).get(entry.entry_id,{}).get(SPA)
        if client is not None:
            source_entry_id=entry.entry_id
        return client
    # The observer sends no commands. It can resume after a source reload,
    # while the default provider used by any control transport stays pinned.
    return provider(resolve,follow_replacements=follow_replacements)
