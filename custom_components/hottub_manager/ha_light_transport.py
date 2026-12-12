"""Dormant HA light transport bridge, only for a reviewed exclusive caller.

The caller must supply a pinned physical frame provider, a command context,
and an independent authorization callback to FlashRunner. No setup, services,
or automatic callbacks instantiate this bridge.
"""
import hashlib
import json
from .actuator import PreTransmissionRejected
from .light_flash import LightTransport
from .spa_frames import FrameProvider

def create_light_transport(hass,registry,thermostat,light,frames,clock,context,*,guard=lambda:True):
    if not isinstance(thermostat,str) or not thermostat.startswith("climate.") or not isinstance(light,str) or not light.startswith("light."):
        raise ValueError("Expected a mapped spa climate and light")
    if not isinstance(frames,FrameProvider) or frames.follow_replacements:
        raise ValueError("Expected a pinned physical frame provider")
    def identity():
        climate=registry.async_get(thermostat)
        selected=registry.async_get(light)
        if (climate is None or selected is None or climate.platform!="spaclient"
                or selected.platform!="spaclient" or not climate.config_entry_id
                or climate.config_entry_id!=selected.config_entry_id or not climate.device_id
                or climate.device_id!=selected.device_id):
            raise ValueError("Light not on the configured spa")
        uid=selected.unique_id
        channel=next((n for n in (1,2) if isinstance(uid,str) and uid.endswith("#light_"+str(n))),None)
        if channel is None or not isinstance(climate.unique_id,str) or not climate.unique_id:
            raise ValueError("Light channel identity unavailable")
        return climate.config_entry_id,climate.device_id,climate.unique_id,uid,channel
    pinned=identity()
    def check():
        if identity()!=pinned:
            raise ValueError("Light source changed")
    def reported():
        check()
        state=hass.states.get(light)
        return {"on":True,"off":False}.get(state.state) if state is not None else None
    async def checked_frames():
        check()
        frame=await frames()
        check()
        return frame
    async def send(target):
        # These checks are synchronous and precede the only service call.
        # Failure proves that this edge was not sent, so an untouched event
        # can be consumed without leaving a false uncertain-write recovery.
        try:
            if guard() is not True:
                raise ValueError("Lighting authorization changed")
            check()
            if reported() is not (not target):
                raise ValueError("Light state changed")
            client=frames.resolve()
            if client is None or client is not frames.identity:
                raise ValueError("Spa Client replaced")
            getter=getattr(client,"get_light",None)
            if not callable(getter) or getter(pinned[-1]) is not (not target):
                raise ValueError("Spa Client toggle cache does not agree with the physical precondition")
        except Exception as exc:
            raise PreTransmissionRejected("Light precondition changed before transmission") from exc
        # Once the public service is entered, a failure may follow a real
        # device write and must retain unresolved intent for review.
        await hass.services.async_call("light","turn_on" if target else "turn_off",
                                       {"entity_id":light},blocking=True,context=context)
    transport=LightTransport(checked_frames,reported,send,clock,pinned[-1])
    transport.source=hashlib.sha256(json.dumps(pinned,separators=(",",":")).encode()).hexdigest()
    return transport


def create_pinned_light_transport(hass,thermostat,light,clock,context,*,guard=lambda:True):
    """Production factory binds frames to the same configured thermostat."""
    from homeassistant.helpers import entity_registry as er
    from .ha_spa_frames import create_frame_provider
    frames=create_frame_provider(hass,thermostat,follow_replacements=False)
    return create_light_transport(hass,er.async_get(hass),thermostat,light,frames,clock,context,guard=guard)
