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
    from .panel import async_register
    import logging
    try:
        await async_register(hass,entry.entry_id)
    except Exception:
        logging.getLogger(__name__).exception("Unable to register bundled Hot Tub Manager panel")
    entry.async_on_unload(entry.add_update_listener(_reload_options))
    return True

async def async_unload_entry(hass, entry):
    unloaded=await hass.config_entries.async_unload_platforms(entry, ["sensor"])
    if unloaded:
        from .panel import async_remove
        async_remove(hass,entry.entry_id)
    return unloaded

async def _reload_options(hass, entry):
    from .source_config import runtime_options
    observer=entry.runtime_data
    # Only skip reload for a schedule already applied by the validated edit
    # service. Other option changes (including external schedule edits) reload.
    async with observer.mutation_lock:
        if (runtime_options(entry.options)==observer.loaded_runtime_options
                and entry.options.get("schedule")==observer.settings):
            return
    await hass.config_entries.async_reload(entry.entry_id)
