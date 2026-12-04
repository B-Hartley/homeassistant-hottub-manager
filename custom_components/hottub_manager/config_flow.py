"""Select a thermostat and locally configured temperature preferences."""
import math
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from . import DOMAIN

class HotTubManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            climate = user_input["thermostat"]
            state = self.hass.states.get(climate)
            target = user_input["normal_target"]
            threshold = user_input["finish_threshold"]
            if not state or state.state in ("unknown", "unavailable"):
                errors["thermostat"] = "unavailable"
            elif state.attributes.get("temperature_unit", self.hass.config.units.temperature_unit) != "°C":
                errors["thermostat"] = "celsius_required"
            elif not all(math.isfinite(v) for v in (target, threshold)) or not 28 <= threshold <= target <= 40:
                errors["base"] = "invalid_temperature"
            else:
                from homeassistant.helpers import entity_registry as er
                registry = er.async_get(self.hass)
                source = registry.async_get(climate)
                identity = source.id if source else climate
                await self.async_set_unique_id(identity)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Hot Tub Manager", data=user_input)
        schema = vol.Schema({
            vol.Required("thermostat"): selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Optional("outside"): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required("normal_target", default=38.0): vol.Coerce(float),
            vol.Required("finish_threshold", default=35.0): vol.Coerce(float),
            vol.Required("net_rate", default=1.8): vol.All(vol.Coerce(float), vol.Range(min=0.1,max=10)),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
