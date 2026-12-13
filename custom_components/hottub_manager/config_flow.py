"""Select a thermostat and locally configured temperature preferences."""
from homeassistant.core import callback
from .schedule_settings import default_settings, validate_settings
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from . import DOMAIN
from .activity_inputs import BINARY_FIELDS
from .grid_inputs import BINDINGS
from .source_config import source_config,preferences
from .writer_inventory import inventory_options
from .ha_light_commissioning import lighting_options
from .maintenance import KINDS,DEFAULT_INTERVALS,maintenance_options,options_from_form
from .telegram_adapter import normalize_options as telegram_options
from .schedule_edit import validate_live
from homeassistant.util import dt as dt_util
from homeassistant.helpers import entity_registry as er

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
            try:
                updated = preferences(user_input)
            except (ValueError, TypeError, KeyError):
                errors["base"] = "invalid_temperature"
            if not state or state.state in ("unknown", "unavailable"):
                errors["thermostat"] = "unavailable"
            elif state.attributes.get("temperature_unit", self.hass.config.units.temperature_unit) != "°C":
                errors["thermostat"] = "celsius_required"
            if not errors:
                from homeassistant.helpers import entity_registry as er
                registry = er.async_get(self.hass)
                source = registry.async_get(climate)
                identity = source.id if source else climate
                await self.async_set_unique_id(identity)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Hot Tub Manager", data=updated)
        schema = vol.Schema({
            vol.Required("thermostat"): selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Optional("outside"): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required("normal_target", default=38.0): vol.Coerce(float),
            vol.Required("finish_threshold", default=35.5): vol.Coerce(float),
            vol.Required("learn_from_mode",default=False): bool,
            vol.Required("net_rate", default=1.8): vol.All(vol.Coerce(float), vol.Range(min=0.1,max=10)),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class ScheduleOptions(config_entries.OptionsFlow):
    """Temporary administrator JSON editor until the planner card is ready."""
    async def async_step_init(self,user_input=None):
        entry=self.config_entry
        errors={}
        current=source_config(entry)
        if user_input is not None:
            try:
                updated=preferences(user_input)
                atomic={key:user_input['verified_'+key+'_source'] for key in ('people','lid') if user_input.get('verified_'+key+'_source')}
                if len(set(atomic.values()))!=len(atomic) or any(
                    not isinstance(e,str) or not e.startswith('sensor.') or not user_input.get(key)
                    or e==user_input.get(key) or (source:=er.async_get(self.hass).async_get(e)) is None or source.platform!='mqtt'
                    for key,e in atomic.items()):
                    errors['base']='invalid_frame_evidence'
                try:
                    telegram={"telegram_planner_enabled":user_input.get("telegram_planner_enabled",False),
                        "telegram_source":user_input.get("telegram_source"),
                        "telegram_allowed_pairs":user_input.get("telegram_allowed_pairs","")}
                    enabled,entity,_=telegram_options(telegram)
                    if entity:
                        selected=er.async_get(self.hass).async_get(entity)
                        if selected is None or selected.platform!="telegram_bot":
                            raise ValueError("Invalid Telegram source")
                except ValueError:
                    errors["base"]="invalid_telegram"
                try:
                    maintenance=options_from_form(user_input)
                    if any(self.hass.states.get(e) is None for e in maintenance["maintenance_sources"].values()):
                        raise ValueError("Unknown maintenance source")
                except ValueError:
                    errors["base"]="invalid_maintenance"
                benchmark=user_input.get("legacy_target_entity")
                if benchmark and (not isinstance(benchmark,str) or not benchmark.startswith("sensor.")
                        or self.hass.states.get(benchmark) is None):
                    errors["legacy_target_entity"]="invalid_legacy_target"
                try:
                    inventory=inventory_options(user_input.get("commissioning_writers",[]),
                        user_input.get("commissioning_inventory_reviewed",False))
                    if any(self.hass.states.get(e) is None for e in inventory["commissioning_writers"]):
                        raise ValueError("Unknown writer")
                except ValueError:
                    errors["commissioning_writers"]="invalid_inventory"
                if user_input.get("automatic_acceptance_enabled") is True and (
                        user_input.get("supervised_test_enabled") is not True
                        or user_input.get("commissioning_inventory_reviewed") is not True):
                    errors["automatic_acceptance_enabled"]="automatic_requires_review"
                try:
                    lighting=lighting_options(user_input.get("lighting_writers",[]),
                        user_input.get("lighting_inventory_reviewed",False),
                        user_input.get("lighting_test_enabled",False))
                    if any(self.hass.states.get(e) is None for e in lighting["lighting_writers"]):
                        raise ValueError("Unknown light writer")
                    if lighting["lighting_test_enabled"] and (user_input.get("supervised_test_enabled") is True
                            or not str(user_input.get("lights","")).startswith("light.")):
                        raise ValueError("Lighting test needs a mapped light and exclusive test mode")
                except ValueError:
                    errors["lighting_writers"]="invalid_lighting_inventory"
                # An entry's identity and learned history belong to one physical spa.
                registry=er.async_get(self.hass)
                selected=registry.async_get(updated["thermostat"])
                if updated["thermostat"]!=current["thermostat"] and (selected is None or selected.id!=entry.unique_id):
                    errors["thermostat"]="different_spa"
                state=self.hass.states.get(updated["thermostat"])
                if state is None or state.state in ("unknown","unavailable"):
                    errors["thermostat"]="unavailable"
                elif state.attributes.get("temperature_unit",self.hass.config.units.temperature_unit)!="°C":
                    errors["thermostat"]="celsius_required"
                outside=updated["outside"]
                if outside:
                    sensor=self.hass.states.get(outside)
                    if sensor is None or sensor.state in ("unknown","unavailable") or sensor.attributes.get("unit_of_measurement")!="°C":
                        errors["outside"]="invalid_outside"
                observer=entry.runtime_data
                async with observer.mutation_lock:
                    settings=entry.options.get("schedule",default_settings(current["normal_target"]))
                    minimum=updated["finish_threshold"]
                    zone=self.hass.config.time_zone
                    validate_settings(settings,minimum,40,zone)
                    now=dt_util.now()
                    validate_live(settings,observer.session_store.state,now,zone,minimum,40)
                    if any(b.end>now.timestamp() and b.target<minimum for b in observer.session_store.state.bookings):
                        raise ValueError("Existing booking below new minimum")
                    if not errors:
                        return self._save(entry,user_input,updated,settings,inventory,maintenance,telegram,atomic,lighting)
            except (ValueError,TypeError,KeyError):
                errors["base"]="invalid_preferences"
        return self._form(entry,current,errors)

    def _save(self,entry,user_input,updated,settings,inventory,maintenance,telegram,atomic,lighting):
            return self.async_create_entry(title="",data={**entry.options,**updated,**inventory,**maintenance,**telegram,**lighting,"activity_evidence_bindings":atomic,"schedule":settings,"supervised_test_enabled":user_input.get("supervised_test_enabled") is True,"automatic_acceptance_enabled":user_input.get("automatic_acceptance_enabled") is True,"legacy_target_entity":user_input.get("legacy_target_entity"),"control_strategy":user_input.get("control_strategy","optimized"),"octopus_repeating":user_input["octopus_repeating"],"outage_inverted":user_input["outage_inverted"],"auto_extend":user_input["auto_extend"],"auto_finish":user_input["auto_finish"],"fixed_rates_confirmed":user_input["fixed_rates_confirmed"],"currency":user_input["currency"],**{k:user_input.get(k) for k in BINDINGS},"cheap_rate":user_input["cheap_rate"],"standard_rate":user_input["standard_rate"],"heater_power":user_input["heater_power"],"activity_bindings":{key:user_input[key] for key in (*BINARY_FIELDS,"lid","jets_second") if user_input.get(key)}})
    def _form(self,entry,current,errors):
        try:
            maintenance_sources,maintenance_days,maintenance_enabled=maintenance_options(entry.options)
        except ValueError:
            maintenance_sources,maintenance_days,maintenance_enabled={},DEFAULT_INTERVALS,False
        return self.async_show_form(step_id="init",data_schema=vol.Schema({
            vol.Required("thermostat",default=current["thermostat"]):selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Optional("outside",**({"default":current["outside"]} if current.get("outside") else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor",device_class="temperature")),
            vol.Required("normal_target",default=current["normal_target"]):vol.Coerce(float),
            vol.Required("finish_threshold",default=current["finish_threshold"]):vol.Coerce(float),
            vol.Required("net_rate",default=current["net_rate"]):vol.All(vol.Coerce(float),vol.Range(min=.1,max=10)),
            vol.Required("learn_from_mode",default=current.get("learn_from_mode",False)):bool,
            **{vol.Optional(key, **({"default":entry.options["activity_bindings"][key]} if key in entry.options.get("activity_bindings",{}) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor","switch","light"])) for key in BINARY_FIELDS},
            vol.Optional("jets_second", **({"default":entry.options["activity_bindings"]["jets_second"]} if "jets_second" in entry.options.get("activity_bindings",{}) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor","switch"])),
            vol.Optional("lid", **({"default":entry.options["activity_bindings"]["lid"]} if "lid" in entry.options.get("activity_bindings",{}) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            **{vol.Optional(k,**({"default":entry.options[k]} if entry.options.get(k) else {})):selector.EntitySelector(selector.EntitySelectorConfig(domain=d)) for k,d in BINDINGS.items()},
            vol.Optional("legacy_target_entity",**({"default":entry.options["legacy_target_entity"]} if entry.options.get("legacy_target_entity") else {})):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor",device_class="temperature")),
            vol.Optional("commissioning_writers",default=entry.options.get("commissioning_writers",[])):
                selector.EntitySelector(selector.EntitySelectorConfig(domain=["automation","script"],multiple=True)),
            # Do not carry a prior attestation forward implicitly on options edits.
            vol.Required("commissioning_inventory_reviewed",default=False):bool,
            vol.Required("supervised_test_enabled",default=False):bool,
            vol.Required("automatic_acceptance_enabled",default=False):bool,
            vol.Required("control_strategy",default=entry.options.get("control_strategy","optimized")):vol.In(["optimized","native"]),
            vol.Optional("lighting_writers",default=entry.options.get("lighting_writers",[])):
                selector.EntitySelector(selector.EntitySelectorConfig(domain=["automation","script"],multiple=True)),
            vol.Required("lighting_inventory_reviewed",default=False):bool,
            vol.Required("lighting_test_enabled",default=False):bool,
            **{vol.Optional("verified_"+k+"_source",**({"default":entry.options["activity_evidence_bindings"][k]} if k in entry.options.get("activity_evidence_bindings",{}) else {})):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor",integration="mqtt")) for k in ("people","lid")},
            vol.Required("telegram_planner_enabled",default=False):bool,
            vol.Optional("telegram_source",**({"default":entry.options["telegram_source"]} if entry.options.get("telegram_source") else {})):
                selector.EntitySelector(selector.EntitySelectorConfig(domain=["event","notify"],integration="telegram_bot")),
            vol.Optional("telegram_allowed_pairs",default=entry.options.get("telegram_allowed_pairs","")):
                selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            **{vol.Optional("maintenance_"+k+"_source",**({"default":maintenance_sources[k]} if k in maintenance_sources else {})):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="input_button")) for k in KINDS},
            **{vol.Required("maintenance_"+k+"_days",default=maintenance_days[k]):
                vol.All(vol.Coerce(int),vol.Range(min=0,max=730)) for k in KINDS},
            vol.Required("maintenance_logging_enabled",default=maintenance_enabled):bool,
            vol.Required("octopus_repeating",default=entry.options.get("octopus_repeating",False)):bool,
            vol.Required("outage_inverted",default=entry.options.get("outage_inverted",False)):bool,
            vol.Required("auto_extend",default=entry.options.get("auto_extend",False)):bool,
            vol.Required("auto_finish",default=entry.options.get("auto_finish",False)):bool,
            vol.Required("currency",default=entry.options.get("currency","GBP")):vol.In(["GBP","EUR","USD"]),
            vol.Required("fixed_rates_confirmed",default=entry.options.get("fixed_rates_confirmed",False)):bool,
            vol.Required("cheap_rate",default=entry.options.get("cheap_rate",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=10)),
            vol.Required("standard_rate",default=entry.options.get("standard_rate",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=10)),
            vol.Required("heater_power",default=entry.options.get("heater_power",0)):vol.All(vol.Coerce(float),vol.Range(min=0,max=20)),
        }),errors=errors)
