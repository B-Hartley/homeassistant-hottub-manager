"""Serve the packaged advisory card and register it in storage-mode Lovelace."""
import logging
from pathlib import Path
from urllib.parse import urlsplit

from homeassistant.components.http import StaticPathConfig
from homeassistant.components import frontend
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import LovelaceYAML
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState

from .version import VERSION

_LOGGER = logging.getLogger(__name__)
CARD_PATH = "/hottub_manager_static/hottub-manager-card.js"
LEGACY_PATH = "/local/hottub-manager-card.js"
DASHBOARD_PATH = "hot-tub-manager"


def _is_card_resource(url):
    """Own only the two known root-relative URLs, never another origin."""
    if not isinstance(url, str) or not url.startswith("/"):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return not parsed.scheme and not parsed.netloc and parsed.path in (CARD_PATH, LEGACY_PATH)


async def async_register_resource(resources):
    """Keep one managed resource, without modifying unrelated resources."""
    if not resources.loaded:
        await resources.async_load()
        resources.loaded = True
    url = f"{CARD_PATH}?v={VERSION}"
    items = [item for item in resources.async_items()
             if _is_card_resource(item["url"])]
    if items:
        first = items[0]
        if first["url"] != url or first.get("type") != "module":
            await resources.async_update_item(first["id"], {"url": url, "res_type": "module"})
        for item in items[1:]:
            await resources.async_delete_item(item["id"])
    else:
        await resources.async_create_item({"url": url, "res_type": "module"})


def register_dashboard(hass, lovelace):
    """Expose a managed dashboard without overwriting a user's dashboard."""
    if DASHBOARD_PATH in lovelace.dashboards or frontend.async_panel_exists(hass, DASHBOARD_PATH):
        return
    config = {
        "title": "Hot Tub Manager", "icon": "mdi:hot-tub",
        "require_admin": True, "show_in_sidebar": True,
        "filename": str(Path(__file__).parent / "dashboard.yaml"),
        "mode": "yaml",
    }
    dashboard = LovelaceYAML(hass, DASHBOARD_PATH, config)
    frontend.async_register_built_in_panel(
        hass, "lovelace", frontend_url_path=DASHBOARD_PATH,
        require_admin=True, show_in_sidebar=True,
        sidebar_title=config["title"], sidebar_icon=config["icon"],
        config={"mode": "yaml"},
    )
    lovelace.dashboards[DASHBOARD_PATH] = dashboard


async def async_setup_frontend(hass):
    """Register static path once and defer storage work until HA is ready."""
    if hass.data.get("hottub_manager_frontend_started"):
        return
    if not hasattr(hass, "http") or hass.http is None:
        return
    try:
        await hass.http.async_register_static_paths([
            StaticPathConfig(CARD_PATH, str(Path(__file__).parent / "www" / "hottub-manager-card.js"), False)
        ])
    except Exception:
        # Frontend availability must not prevent observation or learning. Leave
        # the flag unset so a later setup attempt can retry the static route.
        _LOGGER.exception("Could not serve Hot Tub Manager card; advisory backend remains available")
        return
    hass.data["hottub_manager_frontend_started"] = True

    async def register(_event=None):
        try:
            lovelace = hass.data.get(LOVELACE_DATA)
            resources = getattr(lovelace, "resources", None)
            if resources is None or not hasattr(resources, "async_create_item"):
                _LOGGER.warning("Lovelace storage resources unavailable; add %s manually", CARD_PATH)
                return
            await async_register_resource(resources)
            register_dashboard(hass, lovelace)
        except Exception:
            _LOGGER.exception("Could not register Hot Tub Manager card; advisory backend remains available")

    if hass.state == CoreState.running:
        await register()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, register)
