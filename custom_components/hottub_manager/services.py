"""Administrator-only planning mutations; no physical control."""
import uuid
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.config_entries import ConfigEntryState
from . import DOMAIN
from .source_config import source_config

COMMANDS=("use_now","ready_by","extend","end","skip_next","pause","resume","boost")
SCHEMA=vol.Schema({
    vol.Required("entry_id"):cv.string,
    vol.Required("command"):vol.In(COMMANDS),
    vol.Required("revision"):vol.All(vol.Coerce(int),vol.Range(min=0)),
    vol.Optional("target"):vol.All(vol.Coerce(float),vol.Range(min=28,max=40)),
    vol.Optional("minutes"):vol.All(vol.Coerce(int),vol.Range(min=1,max=360)),
    vol.Optional("start"):cv.datetime,
})

def register(hass):
    async def supervised_test(call):
        from .ha_supervised_evidence import administrator
        actor=call.context.user_id
        if not await administrator(hass,actor):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        owner=getattr(entry.runtime_data,"controller_owner",None)
        if owner is None:
            raise HomeAssistantError("Controller unavailable")
        command=data.pop("command")
        confirmed=data.pop("confirm",False)
        from .supervised_request import validate_request
        try:
            validate_request(command,data,confirmed)
            return await owner.supervised_action(actor,command,**data)
        except PermissionError as err:
            raise Unauthorized() from err
        except (ValueError,RuntimeError,KeyError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"supervised_test",supervised_test,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("command"):vol.In(("prepare","execute","cancel","inspect_recovery","review_recovery")),
            vol.Optional("target"):vol.All(vol.Coerce(float),vol.Range(min=28,max=40)),
            vol.Optional("token"):cv.string,vol.Optional("operation"):cv.string,
            vol.Optional("confirm",default=False):bool}),
        supports_response=SupportsResponse.ONLY)

    async def maintenance_command(call):
        from .ha_supervised_evidence import administrator
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        try:
            return await entry.runtime_data.maintenance_command(**data)
        except (ValueError,RuntimeError,OSError,KeyError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"maintenance_command",maintenance_command,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("command"):vol.In(("import_legacy","record")),
            vol.Required("revision"):vol.All(int,vol.Range(min=0)),
            vol.Required("confirm"):bool,vol.Optional("kind"):vol.In(("chlorine","filter","water"))}),
        supports_response=SupportsResponse.ONLY)

    async def history_import(call):
        user=await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_admin or not user.is_active:
            raise Unauthorized()
        entry=hass.config_entries.async_get_entry(call.data["entry_id"])
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        from .recorder_import import import_history
        try:
            return await import_history(hass,entry.runtime_data,call.data["days"],call.data["replace_existing"],
                                        dry_run=call.data["dry_run"])
        except (ValueError,RuntimeError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"history_import",history_import,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Optional("days",default=3):vol.All(int,vol.Range(min=1,max=14)),
            vol.Optional("replace_existing",default=False):bool,
            vol.Optional("dry_run",default=False):bool}),
        supports_response=SupportsResponse.ONLY)

    async def schedule_edit(call):
        user=await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_admin or not user.is_active:
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        try:
            await entry.runtime_data.schedule_edit(**data)
        except (ValueError,TypeError,KeyError) as err:
            raise HomeAssistantError(str(err)) from err
        return {"revision":entry.options["schedule_revision"]}
    hass.services.async_register(DOMAIN,"schedule_edit",schedule_edit,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("scope"):vol.In(["week","date"]),
            vol.Required("day"):vol.Any(int,str),
            vol.Required("index"):vol.In([0,1]),
            vol.Required("revision"):vol.All(int,vol.Range(min=0)),
            vol.Required("patch"):vol.Any(dict,None)}),
        supports_response=SupportsResponse.ONLY)

    async def planner_snapshot(call):
        user=await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_admin or not user.is_active:
            raise Unauthorized()
        if call.data.get("entry_id"):
            entry=hass.config_entries.async_get_entry(call.data["entry_id"])
        else:
            loaded=[e for e in hass.config_entries.async_entries(DOMAIN) if e.state==ConfigEntryState.LOADED]
            if len(loaded)!=1:
                raise HomeAssistantError("Specify entry_id when there is not exactly one loaded Hot Tub Manager")
            entry=loaded[0]
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        from homeassistant.util import dt as dt_util
        from .planner_view import snapshot
        observer=entry.runtime_data
        try:
            result=snapshot(observer.settings,observer.session_store.state,dt_util.now(),
                            hass.config.time_zone,source_config(entry)["finish_threshold"],40)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        result["schedule_revision"]=entry.options.get("schedule_revision",0)
        result["entry_id"]=entry.entry_id
        result["normal_target"]=source_config(entry)["normal_target"]
        result["minimum_target"]=source_config(entry)["finish_threshold"]
        from .telemetry import telemetry
        result["telemetry"]=telemetry(observer.data,observer.last_update_success,entry.options.get("currency","GBP"))
        owner=getattr(observer,"controller_owner",None)
        result["controller"]=await owner.status() if owner is not None else {"state":"not_initialized","physical_commands_enabled":False}
        if owner is not None:
            result["controller"]["diagnostics"]=await owner.diagnostics(call.context.user_id,dt_util.now)
        try:
            result["maintenance"]=await observer.maintenance_snapshot()
        except Exception:
            result["maintenance"]={"status":"unavailable","logging_enabled":False}
        telegram=getattr(observer,"telegram_planner",None)
        result["telegram_planner"]={"status":telegram.status if telegram is not None else getattr(observer,"telegram_setup_status","disabled")}
        result["mode"]="observe_only"
        return result
    hass.services.async_register(DOMAIN,"planner_snapshot",planner_snapshot,
        schema=vol.Schema({vol.Optional("entry_id"):cv.string}),
        supports_response=SupportsResponse.ONLY)

    async def handle(call):
        # Reject unowned automation/system contexts too during this preview.
        user=await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_admin or not user.is_active:
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
            raise HomeAssistantError("Hot Tub Manager entry is not loaded")
        command=data.pop("command")
        revision=data.pop("revision")
        if command in ("use_now","ready_by"):
            data["id"]="once:"+uuid.uuid4().hex
            data.setdefault("target",source_config(entry)["normal_target"])
        if command=="ready_by":
            start=data.get("start")
            if start is None or start.tzinfo is None or start.utcoffset() is None:
                raise HomeAssistantError("Ready By requires a timezone-aware start")
            data["start"]=start.timestamp()
        try:
            await entry.runtime_data.session_command(command,revision,**data)
        except (ValueError,KeyError,TypeError) as err:
            raise HomeAssistantError(str(err)) from err
        return {"revision":entry.runtime_data.session_store.state.revision}
    hass.services.async_register(DOMAIN,"session_command",handle,schema=SCHEMA,supports_response=SupportsResponse.OPTIONAL)
