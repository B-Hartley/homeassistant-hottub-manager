"""Observation-only Hot Tub Manager."""
DOMAIN = "hottub_manager"

async def async_setup_entry(hass, entry):
    from .coordinator import Observer
    observer = Observer(hass, entry)
    await observer.async_config_entry_first_refresh()
    entry.runtime_data = observer
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    return True

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, ["sensor"])
