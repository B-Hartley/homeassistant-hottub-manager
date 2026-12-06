"""Register the bundled administrator planner without editing HA storage."""
from pathlib import Path
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from .version import VERSION

PATH="hottub-manager"
URL="/hottub_manager_assets"
KEY="hottub_manager_frontend"

async def async_register(hass,entry_id):
    data=hass.data.setdefault(KEY,{"static":False,"entries":set(),"owned":False})
    if not data["static"]:
        await hass.http.async_register_static_paths([
            StaticPathConfig(URL,str(Path(__file__).parent/"frontend"),cache_headers=False)])
        data["static"]=True
    if not data["owned"]:
        if frontend.async_panel_exists(hass,PATH):
            raise ValueError("Hot Tub Manager panel URL is already in use")
        await panel_custom.async_register_panel(hass,
            webcomponent_name="hottub-manager-panel",frontend_url_path=PATH,
            sidebar_title="Hot Tub Manager",sidebar_icon="mdi:hot-tub",
            module_url=f"{URL}/hottub-manager-panel.js?v={VERSION}",
            require_admin=True,embed_iframe=False,config={"entry_id":entry_id})
        data["owned"]=True
    data["entries"].add(entry_id)

def async_remove(hass,entry_id):
    data=hass.data.get(KEY)
    if not data:
        return
    data["entries"].discard(entry_id)
    if data["owned"] and not data["entries"]:
        frontend.async_remove_panel(hass,PATH)
        data["owned"]=False
