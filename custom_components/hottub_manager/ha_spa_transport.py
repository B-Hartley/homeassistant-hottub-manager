"""HA service bridge. Not instantiated or registered by observer runtime."""
import hashlib
import json
from homeassistant.helpers import entity_registry as er
from .actuator import PreTransmissionRejected
from .spa_transport import SpaTransport

def create_transport(hass,entity_id,frames,clock,*,write_guard=lambda:True):
    """frames must return verified physical status, not a cached HA state."""
    registry=er.async_get(hass)
    pinned=registry.async_get(entity_id)
    if (pinned is None or not pinned.config_entry_id
            or not isinstance(pinned.unique_id,str) or not pinned.unique_id):
        raise ValueError("Expected registered Spa Client source")
    identity=(pinned.config_entry_id,pinned.unique_id,getattr(pinned,"device_id",None))
    def check():
        entity=registry.async_get(entity_id)
        if entity is None or entity.platform!="spaclient" or not entity.config_entry_id:
            raise ValueError("Expected registered Spa Client climate entity")
        if (entity.config_entry_id,entity.unique_id,getattr(entity,"device_id",None))!=identity:
            raise ValueError("Spa Client source identity changed")
        if not entity_id.startswith("climate."):
            raise ValueError("Expected climate entity")
        state=hass.states.get(entity_id)
        if state is None or state.state in ("unknown","unavailable"):
            raise ValueError("Spa Client unavailable")
        if hass.config.units.temperature_unit!="°C":
            raise ValueError("Celsius HA configuration required")
    check()
    async def send(target):
        # This synchronous boundary is reached after the final packet read.
        # An unload, cancel, option change or expired permit during that read
        # must still prevent entering the physical service.
        try:
            check()
            if write_guard() is not True:
                raise ValueError("Thermostat authorization changed")
        except Exception as err:
            raise PreTransmissionRejected("Thermostat precondition changed before transmission") from err
        await hass.services.async_call("climate","set_temperature",
            {"entity_id":entity_id,"temperature":target},blocking=True)
    async def checked_frames():
        check()
        frame=await frames()
        check()
        return frame
    transport=SpaTransport(checked_frames,send,clock,require_native_ready=True)
    transport.source_identity=hashlib.sha256(json.dumps(identity,separators=(",",":")).encode()).hexdigest()
    return transport
