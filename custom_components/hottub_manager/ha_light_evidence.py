"""Read-only mapping preflight for the existing activity light binding.

A state match at an observer refresh is NOT command acknowledgement or proof
of exclusive control. Resolve the channel through registry identity rather
than the entity name, and never use a light group as a spa light.
"""
def report(registry,states,thermostat,light,telemetry):
    result={"status":"not_mapped","channel":None,"reported":None,"physical":None,
            "authorization":False}
    if not light:
        return result
    result["status"]="source_unverified"
    if not isinstance(light,str) or not light.startswith("light."):
        return result
    climate=registry.async_get(thermostat)
    selected=registry.async_get(light)
    if (climate is None or selected is None
            or climate.platform!="spaclient" or selected.platform!="spaclient"
            or not climate.config_entry_id or climate.config_entry_id!=selected.config_entry_id
            or not climate.device_id or climate.device_id!=selected.device_id):
        return result
    uid=selected.unique_id
    if not isinstance(uid,str):
        return result
    channel=next((n for n in (1,2) if uid.endswith("#light_"+str(n))),None)
    if channel is None:
        return result
    result["channel"]=channel
    current=states.get(light)
    reported={"on":True,"off":False}.get(current.state) if current is not None else None
    physical=telemetry.get("spa_physical_light"+str(channel))
    if telemetry.get("available") is not True or telemetry.get("spa_status")!="fresh_high_range" or type(physical) is not bool:
        physical=None
    result.update(reported=reported,physical=physical)
    if physical is None:
        result["status"]="packet_unavailable"
    elif reported is None:
        result["status"]="entity_unavailable"
    else:
        result["status"]="sample_match" if physical==reported else "sample_mismatch"
    return result

def mapped_light_report(hass,entry,telemetry):
    from .source_config import source_config
    try:
        from homeassistant.helpers import entity_registry as er
        return report(er.async_get(hass),hass.states,source_config(entry)["thermostat"],
                      entry.options.get("activity_bindings",{}).get("lights"),telemetry)
    except Exception:
        return {"status":"source_unverified","channel":None,"reported":None,
                "physical":None,"authorization":False}
