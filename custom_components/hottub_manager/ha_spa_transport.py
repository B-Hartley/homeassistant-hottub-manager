"""HA service bridge. Not instantiated or registered by observer runtime."""
from homeassistant.helpers import entity_registry as er
from .spa_transport import SpaTransport

def create_transport(hass,entity_id,frames,clock):
    """frames must return verified physical status, not a cached HA state."""
    registry=er.async_get(hass)
    def check():
        entity=registry.async_get(entity_id)
        if entity is None or entity.platform!="spaclient" or not entity.config_entry_id:
            raise ValueError("Expected registered Spa Client climate entity")
        if not entity_id.startswith("climate."):
            raise ValueError("Expected climate entity")
        state=hass.states.get(entity_id)
        if state is None or state.state in ("unknown","unavailable"):
            raise ValueError("Spa Client unavailable")
        if hass.config.units.temperature_unit!="°C":
            raise ValueError("Celsius HA configuration required")
    check()
    async def send(target):
        check()
        await hass.services.async_call("climate","set_temperature",
            {"entity_id":entity_id,"temperature":target},blocking=True)
    return SpaTransport(frames,send,clock)
