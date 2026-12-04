"""Observation-only Hot Tub Manager."""
DOMAIN = "hottub_manager"

async def async_setup(hass, config):
    from .services import register
    register(hass)
    return True

async def async_setup_entry(hass, entry):
    from .coordinator import Observer
    observer = Observer(hass, entry)
    await observer.async_config_entry_first_refresh()
    entry.runtime_data = observer
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    entry.async_on_unload(entry.add_update_listener(_reload_options))
    return True

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, ["sensor"])

async def _reload_options(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
