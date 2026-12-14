"""Administrator-only planning mutations; no physical control."""
import uuid
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.config_entries import ConfigEntryState
from . import DOMAIN
from .source_config import source_config
from .planner_view import snapshot

COMMANDS=("use_now","ready_by","extend","end","skip_next","pause","resume","boost",
          "edit_booking","cancel_booking","restore_booking")
SCHEMA=vol.Schema({
    vol.Required("entry_id"):cv.string,
    vol.Required("command"):vol.In(COMMANDS),
    vol.Required("revision"):vol.All(vol.Coerce(int),vol.Range(min=0)),
    vol.Optional("target"):vol.All(vol.Coerce(float),vol.Range(min=28,max=40)),
    vol.Optional("minutes"):vol.All(vol.Coerce(int),vol.Range(min=1,max=360)),
    vol.Optional("start"):cv.datetime,
    vol.Optional("local_start"):cv.string,
    vol.Optional("booking_id"):cv.string,
    vol.Optional("schedule_revision"):vol.All(int,vol.Range(min=0)),
})

def loaded_observer(entry):
    """A failed unload can leave HA's entry marked loaded after revocation."""
    if entry is None or entry.domain!=DOMAIN or entry.state!=ConfigEntryState.LOADED:
        raise HomeAssistantError("Hot Tub Manager entry is not loaded")
    observer=getattr(entry,"runtime_data",None)
    if observer is None or getattr(observer,"closed",False):
        raise HomeAssistantError("Hot Tub Manager is unloading; reload before making changes")
    return observer

def register(hass):
    from .ha_supervised_evidence import administrator
    async def supervised_test(call):
        actor=call.context.user_id
        if not await administrator(hass,actor):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        owner=getattr(observer,"controller_owner",None)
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
            vol.Required("command"):vol.In(("prepare","execute","prepare_local","execute_local","prepare_probe","execute_probe","cancel","inspect_recovery","review_recovery")),
            vol.Optional("target"):vol.All(vol.Coerce(float),vol.Range(min=28,max=40)),
            vol.Optional("token"):cv.string,vol.Optional("operation"):cv.string,
            vol.Optional("confirm",default=False):bool}),
        supports_response=SupportsResponse.ONLY)

    async def automatic_control(call):
        actor=call.context.user_id
        if not await administrator(hass,actor):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        owner=getattr(observer,"controller_owner",None)
        if owner is None:
            raise HomeAssistantError("Controller unavailable")
        command=data.pop("command")
        confirmed=data.pop("confirm",False)
        from .supervised_request import validate_automatic_request
        try:
            validate_automatic_request(command,data,confirmed)
            if command=="status":
                return await owner.status()
            if command=="start":
                return await owner.start_automatic(actor)
            if command=="resume":
                return await owner.start_automatic(actor,resume=True)
            if command=="resume_local":
                return await owner.start_automatic(actor,resume=True,locally_witnessed=True)
            result=await owner.supervised_action(actor,"cancel")
            return {**result,"message":"Control cancelled without a new thermostat command. Check the physical target before handing control back."}
        except PermissionError as err:
            raise Unauthorized() from err
        except (ValueError,RuntimeError,KeyError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"automatic_control",automatic_control,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("command"):vol.In(("status","start","resume","resume_local","cancel")),
            vol.Optional("confirm",default=False):bool}),
        supports_response=SupportsResponse.ONLY)

    async def lighting_test(call):
        actor=call.context.user_id
        if not await administrator(hass,actor):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        owner=getattr(observer,"controller_owner",None)
        if owner is None:
            raise HomeAssistantError("Controller unavailable")
        command=data.pop("command")
        confirmed=data.pop("confirm",False)
        from .light_commissioning import validate_request
        try:
            validate_request(command,data,confirmed)
            return await owner.lighting_action(actor,command,**data)
        except PermissionError as err:
            raise Unauthorized() from err
        except (ValueError,RuntimeError,KeyError,OSError,TimeoutError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"lighting_test",lighting_test,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("command"):vol.In(("prepare","execute","cancel","inspect_recovery","review_recovery")),
            vol.Optional("token"):cv.string,vol.Optional("event"):cv.string,
            vol.Optional("observed"):bool,vol.Optional("confirm",default=False):bool}),
        supports_response=SupportsResponse.ONLY)

    async def maintenance_command(call):
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        try:
            return await observer.maintenance_command(**data)
        except (ValueError,RuntimeError,OSError,KeyError) as err:
            raise HomeAssistantError(str(err)) from err
    hass.services.async_register(DOMAIN,"maintenance_command",maintenance_command,
        schema=vol.Schema({vol.Required("entry_id"):cv.string,
            vol.Required("command"):vol.In(("import_legacy","record")),
            vol.Required("revision"):vol.All(int,vol.Range(min=0)),
            vol.Required("confirm"):bool,vol.Optional("kind"):vol.In(("chlorine","filter","water"))}),
        supports_response=SupportsResponse.ONLY)

    async def history_import(call):
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        entry=hass.config_entries.async_get_entry(call.data["entry_id"])
        observer=loaded_observer(entry)
        from .recorder_import import import_history
        try:
            return await import_history(hass,observer,call.data["days"],call.data["replace_existing"],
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
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        try:
            await observer.schedule_edit(**data)
        except (ValueError,TypeError,KeyError,RuntimeError,OSError) as err:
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
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        if call.data.get("entry_id"):
            entry=hass.config_entries.async_get_entry(call.data["entry_id"])
        else:
            loaded=[e for e in hass.config_entries.async_entries(DOMAIN) if e.state==ConfigEntryState.LOADED]
            if len(loaded)!=1:
                raise HomeAssistantError("Specify entry_id when there is not exactly one loaded Hot Tub Manager")
            entry=loaded[0]
        observer=loaded_observer(entry)
        from homeassistant.util import dt as dt_util
        try:
            result=snapshot(observer.settings,observer.session_store.state,dt_util.now(),
                            hass.config.time_zone,source_config(entry)["finish_threshold"],40)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        result["schedule_revision"]=entry.options.get("schedule_revision",0)
        result["entry_id"]=entry.entry_id
        result["normal_target"]=source_config(entry)["normal_target"]
        result["minimum_target"]=source_config(entry)["finish_threshold"]
        result["control_strategy"]=entry.options.get("control_strategy","optimized")
        from .telemetry import telemetry
        result["telemetry"]=telemetry(observer.data,observer.last_update_success,entry.options.get("currency","GBP"))
        from .ha_light_evidence import mapped_light_report
        result["lighting_evidence"]=mapped_light_report(hass,entry,result["telemetry"])
        owner=getattr(observer,"controller_owner",None)
        result["controller"]=await owner.status() if owner is not None else {"state":"not_initialized","physical_commands_enabled":False}
        if owner is not None:
            result["controller"]["diagnostics"]=await owner.diagnostics(call.context.user_id,dt_util.now)
        if owner is not None:
            result["lighting_commissioning"]=await owner.lighting_status(dt_util.now)
        try:
            result["maintenance"]=await observer.maintenance_snapshot()
        except Exception:
            result["maintenance"]={"status":"unavailable","logging_enabled":False}
        telegram=getattr(observer,"telegram_planner",None)
        result["telegram_planner"]={"status":telegram.status if telegram is not None else getattr(observer,"telegram_setup_status","disabled")}
        result["mode"]="automatic_acceptance" if result["controller"]["physical_commands_enabled"] is True else "observe_only"
        return result
    hass.services.async_register(DOMAIN,"planner_snapshot",planner_snapshot,
        schema=vol.Schema({vol.Optional("entry_id"):cv.string}),
        supports_response=SupportsResponse.ONLY)

    async def handle(call):
        # Reject unowned automation/system contexts too during this preview.
        if not await administrator(hass,call.context.user_id):
            raise Unauthorized()
        data=dict(call.data)
        entry=hass.config_entries.async_get_entry(data.pop("entry_id"))
        observer=loaded_observer(entry)
        command=data.pop("command")
        revision=data.pop("revision")
        if command in ("use_now","ready_by"):
            data["id"]="once:"+uuid.uuid4().hex
            data.setdefault("target",source_config(entry)["normal_target"])
        try:
            if command=="boost" and entry.options.get("control_strategy","optimized")=="native":
                raise ValueError("Temporary Boost is not supported by native control; it uses the booked temperature. Use the session controls instead.")
            booking_id=data.pop("booking_id",None)
            if command in ("edit_booking","cancel_booking","restore_booking"):
                if not booking_id or len(booking_id)>128 or "schedule_revision" not in data:
                    raise ValueError("Booking identity and schedule revision required")
                data["id"]=booking_id
                if command=="edit_booking" and not {"target","minutes"}<=set(data):
                    raise ValueError("Edit requires target, duration and start")
            elif booking_id is not None:
                if command not in ("end","extend","boost","skip_next") or not booking_id or len(booking_id)>128 or "schedule_revision" not in data:
                    raise ValueError("Named current/next action requires booking identity and schedule revision")
                data["id"]=booking_id
            if command in ("ready_by","edit_booking"):
                from .booking_time import local_booking_time
                local=data.pop("local_start",None)
                start=data.get("start")
                if local is not None:
                    if start is not None:
                        raise ValueError("Provide local_start or start, not both")
                    start=local_booking_time(local,hass.config.time_zone)
                if start is None or start.tzinfo is None or start.utcoffset() is None:
                    raise ValueError("Ready By requires home local time or a timezone-aware start")
                data["start"]=start.timestamp()
            elif "local_start" in data or "start" in data:
                raise ValueError("Unexpected booking time")
            if command in ("cancel_booking","restore_booking") and ("target" in data or "minutes" in data):
                raise ValueError("Cancel/restore does not accept temperature or duration")
            await observer.session_command(command,revision,**data)
        except (ValueError,KeyError,TypeError,RuntimeError,OSError) as err:
            raise HomeAssistantError(str(err)) from err
        return {"revision":observer.session_store.state.revision}
    hass.services.async_register(DOMAIN,"session_command",handle,schema=SCHEMA,supports_response=SupportsResponse.OPTIONAL)
