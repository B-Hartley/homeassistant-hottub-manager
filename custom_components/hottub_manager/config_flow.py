"""Set up a spa observer and edit its local planning preferences."""

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .activity_inputs import BINARY_FIELDS
from .grid_inputs import BINDINGS
from .ha_light_commissioning import lighting_options
from .ha_source import thermostat_error
from .maintenance import (
    DEFAULT_INTERVALS,
    KINDS,
    maintenance_options,
    options_from_form,
)
from .native_schedule import legacy_source
from .schedule_edit import validate_live
from .schedule_settings import validate_settings
from .source_config import outside_temperature, preferences, source_config
from .telegram_adapter import normalize_options as telegram_options
from .writer_inventory import inventory_options

ACTIVITY_DOMAINS = {
    **{key: ["binary_sensor", "switch", "light"] for key in BINARY_FIELDS},
    "jets_second": ["binary_sensor", "switch"],
    "lid": "sensor",
}
FLAGS = (
    "octopus_repeating",
    "outage_inverted",
    "auto_extend",
    "auto_finish",
    "fixed_rates_confirmed",
)
RATES = {"cheap_rate": 10, "standard_rate": 10, "heater_power": 20}
# Keep the existing native thermostat settings visible on an edit. The
# source-bound review still has to match the saved configuration at resume.
NATIVE_SETTINGS = (
    "commissioning_inventory_reviewed",
    "supervised_test_enabled",
    "automatic_acceptance_enabled",
)
OPT_INS = (
    "lighting_inventory_reviewed",
    "lighting_test_enabled",
    "telegram_planner_enabled",
)


def _entity(domain, **filters):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain, **filters))


def _optional(key, value):
    # Defaults would silently restore a mapping that the user explicitly cleared.
    return vol.Optional(key, description={"suggested_value": value} if value else {})


def _source_fields(current):
    return {
        vol.Required(
            "thermostat", **({"default": current["thermostat"]} if current else {})
        ): _entity("climate", integration="spaclient"),
        _optional("outside", current.get("outside")): _entity("sensor", device_class="temperature"),
        vol.Required("normal_target", default=current.get("normal_target", 38.0)): vol.Coerce(
            float
        ),
        vol.Required("finish_threshold", default=current.get("finish_threshold", 35.5)): vol.Coerce(
            float
        ),
        vol.Required("net_rate", default=current.get("net_rate", 1.8)): vol.All(
            vol.Coerce(float), vol.Range(min=0.1, max=10)
        ),
        vol.Required("learn_from_mode", default=current.get("learn_from_mode", False)): bool,
    }


def _maintenance_fields(options):
    try:
        sources, days, enabled = maintenance_options(options)
    except ValueError:
        sources, days, enabled = {}, DEFAULT_INTERVALS, False
    return {
        **{
            _optional(f"maintenance_{kind}_source", sources.get(kind)): _entity("input_button")
            for kind in KINDS
        },
        **{
            vol.Required(f"maintenance_{kind}_days", default=days[kind]): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=730)
            )
            for kind in KINDS
        },
        vol.Required("maintenance_logging_enabled", default=enabled): bool,
    }


def _options_schema(entry):
    options = entry.options
    activity = options.get("activity_bindings", {})
    evidence = options.get("activity_evidence_bindings", {})
    return vol.Schema(
        {
            **_source_fields(source_config(entry)),
            **{
                _optional(key, activity.get(key)): _entity(domain)
                for key, domain in ACTIVITY_DOMAINS.items()
            },
            **{
                _optional(key, options.get(key)): _entity(domain)
                for key, domain in BINDINGS.items()
            },
            _optional("heater_power_entity", options.get("heater_power_entity")): _entity("sensor", device_class="power"),
            _optional("legacy_target_entity", options.get("legacy_target_entity")): _entity(
                ["sensor", "input_number"]
            ),
            **{
                _optional(key, options.get(key)): _entity(["automation", "script"], multiple=True)
                for key in ("commissioning_writers", "lighting_writers")
            },
            **{
                vol.Required(key, default=options.get("control_strategy") == "native"
                             and options.get(key) is True): bool
                for key in NATIVE_SETTINGS
            },
            **{vol.Required(key, default=False): bool for key in OPT_INS},
            vol.Required(
                "control_strategy", default=options.get("control_strategy", "optimized")
            ): vol.In(["optimized", "native"]),
            **{
                _optional(f"verified_{key}_source", evidence.get(key)): _entity(
                    "sensor", integration="mqtt"
                )
                for key in ("people", "lid")
            },
            _optional("telegram_source", options.get("telegram_source")): _entity(
                ["event", "notify"], integration="telegram_bot"
            ),
            _optional(
                "telegram_allowed_pairs", options.get("telegram_allowed_pairs")
            ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            **_maintenance_fields(options),
            **{vol.Required(key, default=options.get(key, False)): bool for key in FLAGS},
            vol.Required("currency", default=options.get("currency", "GBP")): vol.In(
                ["GBP", "EUR", "USD"]
            ),
            **{
                vol.Required(key, default=options.get(key, 0)): vol.All(
                    vol.Coerce(float), vol.Range(min=0, max=limit)
                )
                for key, limit in RATES.items()
            },
        }
    )


def _source_errors(hass: HomeAssistant, data, expected_id=None) -> dict[str, str]:
    errors = {}
    problem = thermostat_error(hass, data["thermostat"], expected_id)
    if problem:
        errors["thermostat"] = problem
    outside = data.get("outside")
    if outside and (
        not outside.startswith("sensor.") or outside_temperature(hass.states, outside) is None
    ):
        errors["outside"] = "invalid_outside"
    return errors


class InvalidOption(ValueError):
    """A fixed translation key that can safely be shown in the options flow."""


def _frame_bindings(registry, data):
    bindings = {}
    for key in ("people", "lid"):
        if not (entity := data.get(f"verified_{key}_source")):
            continue
        source = registry.async_get(entity)
        if (
            not data.get(key)
            or entity == data[key]
            or entity in bindings.values()
            or not entity.startswith("sensor.")
            or source is None
            or source.platform != "mqtt"
        ):
            raise InvalidOption("invalid_frame_evidence")
        bindings[key] = entity
    return bindings


def _telegram_settings(registry, data):
    settings = {
        "telegram_planner_enabled": data["telegram_planner_enabled"],
        "telegram_source": data.get("telegram_source"),
        "telegram_allowed_pairs": data.get("telegram_allowed_pairs", ""),
    }
    try:
        _, entity, _ = telegram_options(settings)
    except ValueError as err:
        raise InvalidOption("invalid_telegram") from err
    if entity and (
        (source := registry.async_get(entity)) is None or source.platform != "telegram_bot"
    ):
        raise InvalidOption("invalid_telegram")
    return settings


def _maintenance_settings(states, data):
    try:
        settings = options_from_form(data)
    except ValueError as err:
        raise InvalidOption("invalid_maintenance") from err
    if any(states.get(entity) is None for entity in settings["maintenance_sources"].values()):
        raise InvalidOption("invalid_maintenance")
    return settings


def _writer_settings(states, data, errors):
    result = {}
    try:
        inventory = inventory_options(
            data.get("commissioning_writers", []), data["commissioning_inventory_reviewed"]
        )
        if any(states.get(e) is None for e in inventory["commissioning_writers"]):
            raise ValueError
        result.update(inventory)
    except ValueError:
        errors["commissioning_writers"] = "invalid_inventory"

    if data["automatic_acceptance_enabled"] and not (
        data["supervised_test_enabled"] and data["commissioning_inventory_reviewed"]
    ):
        errors["automatic_acceptance_enabled"] = "automatic_requires_review"

    try:
        lighting = lighting_options(
            data.get("lighting_writers", []),
            data["lighting_inventory_reviewed"],
            data["lighting_test_enabled"],
        )
        if any(states.get(e) is None for e in lighting["lighting_writers"]):
            raise ValueError
        if lighting["lighting_test_enabled"] and (
            data["supervised_test_enabled"] or not data.get("lights", "").startswith("light.")
        ):
            raise ValueError
        result.update(lighting)
    except ValueError:
        errors["lighting_writers"] = "invalid_lighting_inventory"
    return result


def _validated_options(hass, entry, data, errors):
    registry = er.async_get(hass)
    benchmark = data.get("legacy_target_entity")
    if benchmark and (not legacy_source(benchmark) or hass.states.get(benchmark) is None):
        errors["legacy_target_entity"] = "invalid_legacy_target"
    return {
        **entry.options,
        **preferences(data),
        **_writer_settings(hass.states, data, errors),
        **_telegram_settings(registry, data),
        **_maintenance_settings(hass.states, data),
        "activity_evidence_bindings": _frame_bindings(registry, data),
        "activity_bindings": {key: data[key] for key in ACTIVITY_DOMAINS if data.get(key)},
        "legacy_target_entity": benchmark,
        "heater_power_entity": data.get("heater_power_entity"),
        **{key: data.get(key) for key in BINDINGS},
        **{
            key: data[key]
            for key in (
                *FLAGS,
                *RATES,
                "supervised_test_enabled",
                "automatic_acceptance_enabled",
                "control_strategy",
                "currency",
            )
        },
    }


def _validate_bookings(settings, state, zone, minimum):
    validate_settings(settings, minimum, 40, zone)
    now = dt_util.now()
    validate_live(settings, state, now, zone, minimum, 40)
    if any(b.end > now.timestamp() and b.target < minimum for b in state.bookings):
        raise ValueError("Existing booking below new minimum")


class HotTubManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create a single manager for each registered spa thermostat."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ScheduleOptions()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors = _source_errors(self.hass, user_input)
            try:
                updated = preferences(user_input)
            except ValueError:
                errors["base"] = "invalid_temperature"
            if not errors:
                entity = updated.pop("thermostat")
                source = er.async_get(self.hass).async_get(entity)
                await self.async_set_unique_id(source.id)
                self._abort_if_unique_id_configured()
                # Older entries could use the entity name before it was registered.
                if entity in self._async_current_ids():
                    return self.async_abort(reason="already_configured")
                return self.async_create_entry(
                    title="Hot Tub Manager", data={"thermostat": entity}, options=updated
                )
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema(_source_fields({})), errors=errors
        )


class ScheduleOptions(config_entries.OptionsFlow):
    """Validate options against the same live session state used by the planner."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self.config_entry
        observer = getattr(entry, "runtime_data", None)
        if observer is None or observer.closed:
            return self.async_abort(reason="not_loaded")
        errors = {}
        if user_input is not None:
            async with observer.mutation_lock:
                if observer.closed or getattr(entry, "runtime_data", None) is not observer:
                    return self.async_abort(reason="not_loaded")
                errors = _source_errors(self.hass, user_input, entry.unique_id)
                try:
                    options = _validated_options(self.hass, entry, user_input, errors)
                    options["schedule"] = observer.settings
                    _validate_bookings(
                        observer.settings,
                        observer.session_store.state,
                        self.hass.config.time_zone,
                        options["finish_threshold"],
                    )
                except InvalidOption as err:
                    errors["base"] = str(err)
                except ValueError:
                    errors["base"] = "invalid_preferences"
                if not errors:
                    # Retain an override only for a verified legacy thermostat rename.
                    if options["thermostat"] == entry.data["thermostat"]:
                        del options["thermostat"]
                    return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(entry), errors=errors
        )
