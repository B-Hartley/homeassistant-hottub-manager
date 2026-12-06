"""Serve the packaged advisory card and register it in storage-mode Lovelace."""
import logging
from pathlib import Path
from urllib.parse import urlsplit

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState

from .version import VERSION

_LOGGER = logging.getLogger(__name__)
CARD_PATH = "/hottub_manager_static/hottub-manager-card.js"
LEGACY_PATH = "/local/hottub-manager-card.js"


async def async_register_resource(resources):
    """Keep one managed resource, without modifying unrelated resources."""
    if not resources.loaded:
        await resources.async_load()
        resources.loaded = True
    url = f"{CARD_PATH}?v={VERSION}"
    items = [item for item in resources.async_items()
             if urlsplit(item["url"]).path == CARD_PATH]
    if items:
        first = items[0]
        if first["url"] != url or first.get("type") != "module":
            await resources.async_update_item(first["id"], {"url": url, "res_type": "module"})
        for item in items[1:]:
            await resources.async_delete_item(item["id"])
    else:
        await resources.async_create_item({"url": url, "res_type": "module"})


async def async_setup_frontend(hass):
    """Register static path once and defer storage work until HA is ready."""
    if hass.data.get("hottub_manager_frontend_started"):
        return
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_PATH, str(Path(__file__).parent / "www" / "hottub-manager-card.js"), False)
    ])
    hass.data["hottub_manager_frontend_started"] = True

    async def register(_event=None):
        try:
            lovelace = hass.data.get("lovelace")
            resources = getattr(lovelace, "resources", None)
            if resources is None or not hasattr(resources, "async_create_item"):
                _LOGGER.warning("Lovelace storage resources unavailable; add %s manually", CARD_PATH)
                return
            # Avoid importing two implementations of the same custom element.
            # Existing manually installed resources remain in place until the
            # administrator removes them; do not register a competing copy.
            if not resources.loaded:
                await resources.async_load()
                resources.loaded = True
            if any(urlsplit(item["url"]).path == LEGACY_PATH
                   for item in resources.async_items()):
                _LOGGER.warning("Legacy Hot Tub Manager card resource found; remove it and restart to use the bundled card")
                return
            await async_register_resource(resources)
        except Exception:
            _LOGGER.exception("Could not register Hot Tub Manager card; advisory backend remains available")

    if hass.state == CoreState.running:
        await register()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, register)
