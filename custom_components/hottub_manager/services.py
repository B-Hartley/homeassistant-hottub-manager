"""Register administrator actions once, independently of loaded config entries."""

from uuid import uuid4

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import config_validation as cv

from . import DOMAIN
from .booking_time import local_booking_time
from .ha_supervised_evidence import administrator
from .light_commissioning import validate_request as validate_lighting
from .maintenance import KINDS
from .planner_view import snapshot
from .source_config import source_config
from .supervised_request import FIELDS, validate_automatic_request, validate_request
from .telemetry import telemetry

NEW_BOOKINGS = ("use_now", "ready_by")
NAMED_BOOKINGS = ("edit_booking", "cancel_booking", "restore_booking")
CURRENT_ACTIONS = ("end", "extend", "boost", "skip_next")
COMMANDS = (*NEW_BOOKINGS, *NAMED_BOOKINGS, *CURRENT_ACTIONS, "pause", "resume")


def _integer(value):
    """Never truncate fractional revisions or interpret booleans as revision numbers."""
    if type(value) is not int:
        raise vol.Invalid("Expected a whole number")
    return value


REVISION = vol.All(_integer, vol.Range(min=0))
TARGET = vol.All(vol.Coerce(float), vol.Range(min=28, max=40))
CONFIRM = vol.Optional("confirm", default=False)


def _resolve_entry(hass, entry_id, *, allow_single):
    if entry_id is not None:
        return hass.config_entries.async_get_entry(entry_id)
    if allow_single:
        loaded = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state == ConfigEntryState.LOADED
        ]
        if len(loaded) == 1:
            return loaded[0]
    raise ServiceValidationError("Specify the Hot Tub Manager entry_id")


def loaded_observer(entry):
    """A failed unload can leave HA's entry marked loaded after revocation."""
    if entry is None or entry.domain != DOMAIN or entry.state != ConfigEntryState.LOADED:
        raise ServiceValidationError("Hot Tub Manager entry is not loaded")
    observer = getattr(entry, "runtime_data", None)
    if observer is None or observer.closed:
        raise HomeAssistantError("Hot Tub Manager is unloading. Reload before making changes.")
    return observer


def _booking_start(data, zone):
    local = data.pop("local_start", None)
    start = data.pop("start", None)
    if local is not None:
        if start is not None:
            raise ValueError("Provide local_start or start, not both")
        start = local_booking_time(local, zone)
    if start is None or start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("Provide a local time or a timezone-aware booking start")
    return start.timestamp()


def _booking_arguments(command, data, entry, zone):
    """Keep internal session commands and service-supplied identifiers separate."""
    booking_id = data.pop("booking_id", None)
    if command in NAMED_BOOKINGS or booking_id is not None:
        if command not in (*NAMED_BOOKINGS, *CURRENT_ACTIONS):
            raise ValueError("Unexpected booking identity")
        if not booking_id or len(booking_id) > 128 or "schedule_revision" not in data:
            raise ValueError("Booking identity and schedule revision required")
        data["id"] = booking_id

    if command in NEW_BOOKINGS:
        data["id"] = "once:" + uuid4().hex
        data.setdefault("target", source_config(entry)["normal_target"])
    if command == "edit_booking" and not {"target", "minutes"} <= data.keys():
        raise ValueError("Edit requires target, duration and start")
    if command in ("ready_by", "edit_booking"):
        data["start"] = _booking_start(data, zone)
    elif "local_start" in data or "start" in data:
        raise ValueError("Unexpected booking time")
    if command not in (*NEW_BOOKINGS, "edit_booking") and (
        "target" in data or ("minutes" in data and command != "extend")
    ):
        raise ValueError("Unexpected temperature or duration")
    return data


class ManagerActions:
    """An authenticated call bound to one loaded manager."""

    def __init__(self, hass, entry, actor):
        self.hass = hass
        self.entry = entry
        self.observer = loaded_observer(entry)
        self.actor = actor

    @property
    def owner(self):
        owner = getattr(self.observer, "controller_owner", None)
        if owner is None:
            raise HomeAssistantError("Controller unavailable")
        return owner

    async def supervised_test(self, command, confirm=False, **data):
        validate_request(command, data, confirm)
        return await self.owner.supervised_action(self.actor, command, **data)

    async def automatic_control(self, command, confirm=False, keep_running=False, wait_for_power_down=False, **data):
        if (keep_running or wait_for_power_down) and command not in ("resume", "resume_local"):
            raise ValueError("Only native resume supports keep_running or wait_for_power_down")
        options = {"keep_running": True} if keep_running else {}
        if wait_for_power_down:
            options["wait_for_power_down"] = True
        validate_automatic_request(command, data, confirm)
        if command == "status":
            return await self.owner.status()
        if command == "enable":
            from .persistent_schedule import enable

            return await enable(self.owner, self.actor)
        if command == "start":
            return await self.owner.start_automatic(self.actor)
        if command == "resume":
            return await self.owner.start_automatic(self.actor, resume=True, **options)
        if command == "resume_local":
            return await self.owner.start_automatic(self.actor, resume=True, locally_witnessed=True, **options)
        result = await self.owner.supervised_action(self.actor, "cancel")
        return {
            **result,
            "message": "Control cancelled without a new thermostat command. Check the physical target before handing control back.",
        }

    async def lighting_test(self, command, confirm=False, **data):
        validate_lighting(command, data, confirm)
        return await self.owner.lighting_action(self.actor, command, **data)

    async def maintenance_command(self, **data):
        return await self.observer.maintenance_command(**data)

    async def history_import(self, **data):
        from .recorder_import import import_history

        return await import_history(self.hass, self.observer, **data)

    async def schedule_edit(self, scope, day, **data):
        # The text selector also accepts a date. The card supplies numeric weekdays.
        if scope == "week" and isinstance(day, str) and day in tuple("0123456"):
            day = int(day)
        await self.observer.schedule_edit(scope=scope, day=day, **data)
        return {"revision": self.entry.options["schedule_revision"]}

    async def session_command(self, command, revision, **data):
        args = _booking_arguments(command, data, self.entry, self.hass.config.time_zone)
        await self.observer.session_command(command, revision, **args)
        return {"revision": self.observer.session_store.state.revision}

    async def planner_snapshot(self):
        from homeassistant.util import dt as dt_util

        from .ha_light_evidence import mapped_light_report

        observer = self.observer
        entry = self.entry
        config = source_config(entry)
        result = snapshot(
            observer.settings,
            observer.session_store.state,
            dt_util.now(),
            self.hass.config.time_zone,
            config["finish_threshold"],
            40,
        )
        result.update(
            schedule_revision=entry.options.get("schedule_revision", 0),
            entry_id=entry.entry_id,
            normal_target=config["normal_target"],
            minimum_target=config["finish_threshold"],
            telemetry=telemetry(
                observer.data, observer.last_update_success, entry.options.get("currency", "GBP")
            ),
        )
        result["lighting_evidence"] = mapped_light_report(self.hass, entry, result["telemetry"])
        owner = self.owner
        result["controller"] = await owner.status()
        result["controller"]["diagnostics"] = await owner.diagnostics(self.actor, dt_util.now)
        result["lighting_commissioning"] = await owner.lighting_status(dt_util.now)
        try:
            result["maintenance"] = await observer.maintenance_snapshot()
        except (ValueError, RuntimeError, OSError, HomeAssistantError):
            result["maintenance"] = {"status": "unavailable", "logging_enabled": False}
        telegram = observer.telegram_planner
        result["telegram_planner"] = {
            "status": telegram.status if telegram is not None else observer.telegram_setup_status
        }
        result["mode"] = (
            "automatic_acceptance"
            if result["controller"]["physical_commands_enabled"] is True
            else "observe_only"
        )
        return result


def register(hass):
    """Every action checks active admin status before resolving any entry."""

    def register_action(action, fields, *, response=SupportsResponse.ONLY):
        allow_single = action is ManagerActions.planner_snapshot
        entry_field = vol.Optional if allow_single else vol.Required

        async def handle(call):
            actor = call.context.user_id
            if not await administrator(hass, actor):
                raise Unauthorized()
            data = dict(call.data)
            entry = _resolve_entry(hass, data.pop("entry_id", None), allow_single=allow_single)
            request = ManagerActions(hass, entry, actor)
            try:
                return await action(request, **data)
            except PermissionError:
                raise Unauthorized() from None
            except ValueError as err:
                raise ServiceValidationError(str(err)) from None
            except (RuntimeError, OSError, KeyError, TypeError, OverflowError):
                # Do not return raw storage, transport or adapter exceptions to the UI.
                raise HomeAssistantError(
                    "Action failed. Refresh the planner and check the current status before retrying."
                ) from None

        hass.services.async_register(
            DOMAIN,
            action.__name__,
            handle,
            schema=vol.Schema({entry_field("entry_id"): cv.string, **fields}),
            supports_response=response,
        )

    register_action(
        ManagerActions.supervised_test,
        {
            vol.Required("command"): vol.In(tuple(FIELDS)),
            vol.Optional("target"): TARGET,
            vol.Optional("token"): cv.string,
            vol.Optional("operation"): cv.string,
            CONFIRM: bool,
        },
    )
    register_action(
        ManagerActions.automatic_control,
        {
            vol.Required("command"): vol.In(
                ("status", "start", "enable", "resume", "resume_local", "cancel")
            ),
            vol.Optional("keep_running", default=False): bool,
            vol.Optional("wait_for_power_down", default=False): bool,
            CONFIRM: bool,
        },
    )
    register_action(
        ManagerActions.lighting_test,
        {
            vol.Required("command"): vol.In(
                ("prepare", "execute", "cancel", "inspect_recovery", "review_recovery")
            ),
            vol.Optional("token"): cv.string,
            vol.Optional("event"): cv.string,
            vol.Optional("observed"): bool,
            CONFIRM: bool,
        },
    )
    register_action(
        ManagerActions.maintenance_command,
        {
            vol.Required("command"): vol.In(("import_legacy", "record", "begin_water_change", "finish_water_change")),
            vol.Required("revision"): REVISION,
            vol.Required("confirm"): bool,
            vol.Optional("kind"): vol.In(KINDS),
        },
    )
    register_action(
        ManagerActions.history_import,
        {
            vol.Optional("days", default=3): vol.All(_integer, vol.Range(min=1, max=14)),
            vol.Optional("replace_existing", default=False): bool,
            vol.Optional("dry_run", default=False): bool,
        },
    )
    register_action(
        ManagerActions.schedule_edit,
        {
            vol.Required("scope"): vol.In(["week", "date"]),
            vol.Required("day"): vol.Any(_integer, str),
            vol.Required("index"): vol.All(_integer, vol.In([0, 1])),
            vol.Required("revision"): REVISION,
            vol.Required("patch"): vol.Any(dict, None),
        },
    )
    register_action(ManagerActions.planner_snapshot, {})
    register_action(
        ManagerActions.session_command,
        {
            vol.Required("command"): vol.In(COMMANDS),
            vol.Required("revision"): REVISION,
            vol.Optional("target"): TARGET,
            vol.Optional("minutes"): vol.All(_integer, vol.Range(min=1, max=360)),
            vol.Optional("start"): cv.datetime,
            vol.Optional("local_start"): cv.string,
            vol.Optional("booking_id"): cv.string,
            vol.Optional("schedule_revision"): REVISION,
        },
        response=SupportsResponse.OPTIONAL,
    )
