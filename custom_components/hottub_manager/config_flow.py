"""Select a thermostat and locally configured temperature preferences."""
import math
import json
from homeassistant.core import callback
from .schedule_settings import default_settings, validate_settings
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from . import DOMAIN
from .activity_inputs import BINARY_FIELDS
from .grid_inputs import BINDINGS

class HotTubManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ScheduleOptions()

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
            vol.Required("learn_from_mode",default=False): bool,
            vol.Required("net_rate", default=1.8): vol.All(vol.Coerce(float), vol.Range(min=0.1,max=10)),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class ScheduleOptions(config_entries.OptionsFlow):
    """Temporary administrator JSON editor until the planner card is ready."""
    async def async_step_init(self,user_input=None):
        entry=self.config_entry
        current=entry.options.get("schedule",default_settings(entry.data["normal_target"]))
        revision=entry.options.get("schedule_revision",0)
        errors={}
        if user_input is not None:
            try:
                if user_input["revision"]!=revision:
                    raise ValueError("Stale revision")
                raw=user_input["schedule"]
                if len(raw)>100000:
                    raise ValueError("Schedule too large")
                settings=validate_settings(json.loads(raw),entry.data["finish_threshold"],40,self.hass.config.time_zone)
            except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
                errors["base"]="invalid_schedule"
            else:
                return self.async_create_entry(title="",data={**entry.options,"schedule":settings,"schedule_revision":revision+1,"fixed_rates_confirmed":user_input["fixed_rates_confirmed"],"currency":user_input["currency"],**{k:user_input.get(k) for k in BINDINGS},"cheap_rate":user_input["cheap_rate"],"standard_rate":user_input["standard_rate"],"heater_power":user_input["heater_power"],"activity_bindings":{key:user_input[key] for key in (*BINARY_FIELDS,"lid") if user_input.get(key)}})
        return self.async_show_form(step_id="init",data_schema=vol.Schema({
            **{vol.Optional(key, **({"default":entry.options["activity_bindings"][key]} if key in entry.options.get("activity_bindings",{}) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor","switch","light"])) for key in BINARY_FIELDS},
            vol.Optional("lid", **({"default":entry.options["activity_bindings"]["lid"]} if "lid" in entry.options.get("activity_bindings",{}) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            **{vol.Optional(k,**({"default":entry.options[k]} if entry.options.get(k) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain=d)) for k,d in BINDINGS.items()},
            vol.Required("currency",default=entry.options.get("currency","GBP")):vol.In(["GBP","EUR","USD"]),
            vol.Required("fixed_rates_confirmed",default=entry.options.get("fixed_rates_confirmed",False)):bool,
            vol.Required("cheap_rate",default=entry.options.get("cheap_rate",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=10)),
            vol.Required("standard_rate",default=entry.options.get("standard_rate",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=10)),
            vol.Required("heater_power",default=entry.options.get("heater_power",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=20)),
            vol.Required("schedule",default=json.dumps(current,indent=2)):selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            vol.Required("revision",default=revision):vol.All(vol.Coerce(int),vol.Range(min=0)),
        }),errors=errors)
