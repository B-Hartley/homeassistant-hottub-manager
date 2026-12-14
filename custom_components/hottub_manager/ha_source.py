"""Resolve thermostat identity independently of its editable entity name."""

from homeassistant.helpers import entity_registry as er

from .source_config import preferences, source_config


def thermostat_error(hass, entity_id, expected_id=None):
    """Check the source without requiring a current water reading or issuing a command."""
    if not isinstance(entity_id, str) or not entity_id.startswith("climate."):
        return "invalid_thermostat"
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable"):
        return "unavailable"
    unit = hass.config.units.temperature_unit
    if unit != "°C" or state.attributes.get("temperature_unit", unit) != "°C":
        return "celsius_required"
    source = er.async_get(hass).async_get(entity_id)
    if expected_id is None:
        if source is None or source.platform != "spaclient":
            return "invalid_thermostat"
    elif (source.id if source else entity_id) != expected_id:
        return "different_spa"
    return None


def validate_entry_source(hass, entry):
    """Follow registry renames, but never adopt a replacement by name."""
    from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

    try:
        config = preferences({"learn_from_mode": False, **source_config(entry)})
    except (KeyError, TypeError, ValueError, OverflowError) as err:
        raise ConfigEntryError(
            "Invalid stored thermostat preferences. Check the entry or restore its backup."
        ) from err
    entity_id = config["thermostat"]
    if not entry.unique_id:
        raise ConfigEntryError("Missing thermostat identity. Check the Hot Tub Manager entry.")
    original = er.async_get(hass).async_get(entry.unique_id)
    if original is not None and original.id == entry.unique_id:
        entity_id = original.entity_id
    error = thermostat_error(hass, entity_id, entry.unique_id)
    if error == "unavailable":
        raise ConfigEntryNotReady("Waiting for the spa thermostat to become available")
    if error == "celsius_required":
        raise ConfigEntryError("Set Home Assistant and the thermostat to Celsius, then reload")
    if error:
        raise ConfigEntryError(
            "The original spa thermostat could not be verified. Check its registry entry."
        )
    if entity_id != config["thermostat"]:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "thermostat": entity_id}
        )


def control_source_current(hass, entry):
    """Require the saved registry identity even before a transport is pinned."""
    entity_id = source_config(entry)["thermostat"]
    source = er.async_get(hass).async_get(entity_id)
    return (
        source is not None
        and source.platform == "spaclient"
        and source.id == entry.unique_id
        and thermostat_error(hass, entity_id, entry.unique_id) is None
    )
