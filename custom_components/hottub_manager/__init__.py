"""Hot Tub Manager lifecycle and native scheduler handover."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .coordinator import Observer

    type HotTubConfigEntry = ConfigEntry[Observer]

DOMAIN = "hottub_manager"
_LOGGER = logging.getLogger(__name__)


async def _async_close_runtime(observer: Observer) -> None:
    """Revoke new requests first, then drain all owners before replacement."""
    observer.begin_shutdown()
    try:
        owner = getattr(observer, "controller_owner", None)
        if owner is not None:
            if getattr(owner, "keep_running", False):
                from .continuation import close_for_restart

                await close_for_restart(owner)
            else:
                await owner.close()
    finally:
        try:
            telegram = getattr(observer, "telegram_planner", None)
            if telegram is not None:
                await telegram.close()
        finally:
            await observer.async_shutdown()


async def async_setup(hass, config):
    from .services import register

    register(hass)
    from .frontend import async_setup_frontend

    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HotTubConfigEntry) -> bool:
    """Validate the thermostat before loading stores, starting timers or forwarding platforms."""
    from .ha_source import control_source_current, validate_entry_source

    validate_entry_source(hass, entry)
    from .coordinator import Observer

    observer = Observer(hass, entry)
    try:
        await observer.async_config_entry_first_refresh()
        from .ha_controller import ControllerOwner

        observer.controller_owner = ControllerOwner(
            hass, entry, source_current=lambda: control_source_current(hass, entry)
        )
        entry.runtime_data = observer
        await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
        if getattr(entry, "options", {}).get("telegram_planner_enabled") is True:
            try:
                from .ha_telegram import TelegramPlanner

                observer.telegram_planner = TelegramPlanner(hass, entry, observer)
                observer.telegram_planner.reconcile()
            except Exception:  # noqa: BLE001 - isolate the optional bot adapter.
                # An optional bot adapter cannot prevent thermal observation.
                # Never log raw bot errors (they can include credentials).
                observer.telegram_setup_status = "adapter_unavailable"
        entry.async_on_unload(entry.add_update_listener(_reload_options))
        if getattr(entry, "options", {}).get("control_strategy") == "native":
            from .continuation import setup_continuation

            await setup_continuation(hass, entry, observer.controller_owner)
    except BaseException:
        try:
            await _async_close_runtime(observer)
        except Exception as err:  # noqa: BLE001 - preserve the original setup exception.
            # Preserve the setup error; optional adapter errors may contain secrets.
            _LOGGER.error("Hot Tub Manager setup cleanup failed (%s)", type(err).__name__)
        if getattr(entry, "runtime_data", None) is observer:
            entry.runtime_data = None
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HotTubConfigEntry) -> bool:
    observer = getattr(entry, "runtime_data", None)
    if observer is not None:
        await _async_close_runtime(observer)
    unloaded = await hass.config_entries.async_unload_platforms(entry, ["sensor"])
    if unloaded and getattr(entry, "runtime_data", None) is observer:
        entry.runtime_data = None
    return unloaded


async def _reload_options(hass: HomeAssistant, entry: HotTubConfigEntry) -> None:
    from .source_config import runtime_options

    observer = getattr(entry, "runtime_data", None)
    if observer is None or observer.closed:
        return
    # Only skip reload for a schedule already applied by the validated edit
    # service. Other option changes (including external schedule edits) reload.
    async with observer.mutation_lock:
        if observer.closed or getattr(entry, "runtime_data", None) is not observer:
            return
        if (
            runtime_options(entry.options) == observer.loaded_runtime_options
            and entry.options.get("schedule") == observer.settings
        ):
            return
    await hass.config_entries.async_reload(entry.entry_id)
