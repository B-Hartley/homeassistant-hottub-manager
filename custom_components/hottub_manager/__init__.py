"""Observation-only Hot Tub Manager."""
DOMAIN = "hottub_manager"

async def async_setup(hass, config):
    from .services import register
    register(hass)
    from .frontend import async_setup_frontend
    await async_setup_frontend(hass)
    return True

async def async_setup_entry(hass, entry):
    from .coordinator import Observer
    observer = Observer(hass, entry)
    await observer.async_config_entry_first_refresh()
    from .ha_controller import ControllerOwner
    observer.controller_owner = ControllerOwner(hass, entry)
    entry.runtime_data = observer
    try:
        await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
        entry.async_on_unload(entry.add_update_listener(_reload_options))
    except BaseException:
        await observer.controller_owner.close()
        raise
    return True

async def async_unload_entry(hass, entry):
    owner=getattr(entry.runtime_data,"controller_owner",None)
    if owner is not None:
        await owner.close()
    return await hass.config_entries.async_unload_platforms(entry, ["sensor"])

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
