"""Verify every registered planning endpoint uses the active admin gate."""
import importlib.util
from pathlib import Path
import sys
import unittest
from types import ModuleType,SimpleNamespace
from unittest.mock import AsyncMock,Mock,patch


class Unauthorized(Exception):
    pass


class ServiceAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        names=("voluptuous","homeassistant","homeassistant.core",
               "homeassistant.exceptions","homeassistant.helpers",
               "homeassistant.helpers.config_validation","homeassistant.config_entries")
        modules={name:ModuleType(name) for name in names}
        for name,module in modules.items():
            parent,_,child=name.rpartition(".")
            if parent in modules:
                setattr(modules[parent],child,module)
        vol=modules["voluptuous"]
        vol.Required=vol.Optional=lambda key,**kwargs:key
        vol.Schema=lambda schema:schema
        for name in ("All","Any","In","Coerce","Range"):
            setattr(vol,name,lambda *args,**kwargs:object())
        cv=modules["homeassistant.helpers.config_validation"]
        cv.string=str
        cv.datetime=object()
        modules["homeassistant.core"].SupportsResponse=SimpleNamespace(ONLY="only",OPTIONAL="optional")
        modules["homeassistant.exceptions"].Unauthorized=Unauthorized
        modules["homeassistant.exceptions"].HomeAssistantError=RuntimeError
        modules["homeassistant.config_entries"].ConfigEntryState=SimpleNamespace(LOADED="loaded")
        path=Path(__file__).resolve().parents[1]/"custom_components/hottub_manager/services.py"
        spec=importlib.util.spec_from_file_location("custom_components.hottub_manager._service_auth_test",path)
        module=importlib.util.module_from_spec(spec)
        self.handlers={}
        def register(domain,name,handler,**kwargs):
            self.handlers[name]=handler
        self.lookup=Mock()
        self.hass=SimpleNamespace(services=SimpleNamespace(async_register=register),
            auth=SimpleNamespace(async_get_user=AsyncMock()),
            config_entries=SimpleNamespace(async_get_entry=self.lookup,async_entries=self.lookup),
            config=SimpleNamespace(time_zone="Europe/London"))
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(module)
            module.register(self.hass)

    async def test_all_service_handlers_reject_inactive_or_unauthenticated_contexts(self):
        self.assertEqual(set(self.handlers),{"supervised_test","automatic_control","lighting_test","maintenance_command","history_import",
            "schedule_edit","planner_snapshot","session_command"})
        for actor,user in ((None,None),("admin",None),
                           ("admin",SimpleNamespace(is_admin=True,is_active=False)),
                           ("member",SimpleNamespace(is_admin=False,is_active=True))):
            self.hass.auth.async_get_user.return_value=user
            for name,handler in self.handlers.items():
                with self.subTest(actor=actor,name=name,user=user):
                    call=SimpleNamespace(context=SimpleNamespace(user_id=actor),data={})
                    with self.assertRaises(Unauthorized):
                        await handler(call)
        self.lookup.assert_not_called()

    async def test_loaded_entry_with_retired_or_missing_runtime_rejects_all_services(self):
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        for observer in (None,SimpleNamespace(closed=True)):
            self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",runtime_data=observer)
            for name,handler in self.handlers.items():
                with self.subTest(name=name,observer=observer):
                    call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),data={"entry_id":"manager"})
                    with self.assertRaisesRegex(RuntimeError,"unloading"):
                        await handler(call)

    async def test_edit_uses_home_timezone_and_exact_booking(self):
        from datetime import datetime,timezone
        observer=SimpleNamespace(session_command=AsyncMock(),session_store=SimpleNamespace(state=SimpleNamespace(revision=2)))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",runtime_data=observer)
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        data={"entry_id":"manager","command":"edit_booking","revision":1,"schedule_revision":4,
              "booking_id":"once:example","local_start":"2026-07-15T19:00","target":39,"minutes":45}
        call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),data=data)
        result=await self.handlers["session_command"](call)
        self.assertEqual(result,{"revision":2})
        observer.session_command.assert_awaited_once_with("edit_booking",1,schedule_revision=4,id="once:example",
            start=datetime(2026,7,15,18,tzinfo=timezone.utc).timestamp(),target=39,minutes=45)
        observer.session_command.reset_mock()
        for bad in ({"local_start":"2026-10-25T01:30"},{"booking_id":""},{"start":datetime.now(timezone.utc)}):
            call.data=data|bad
            with self.assertRaises(RuntimeError):
                await self.handlers["session_command"](call)
        observer.session_command.assert_not_awaited()

    async def test_named_current_action_requires_schedule_revision(self):
        observer=SimpleNamespace(session_command=AsyncMock(),session_store=SimpleNamespace(state=SimpleNamespace(revision=2)))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",runtime_data=observer)
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        data={"entry_id":"manager","command":"end","revision":1,"booking_id":"current"}
        call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),data=data)
        with self.assertRaises(RuntimeError):
            await self.handlers["session_command"](call)
        observer.session_command.assert_not_awaited()
        call.data=data|{"schedule_revision":4}
        await self.handlers["session_command"](call)
        observer.session_command.assert_awaited_once_with("end",1,id="current",schedule_revision=4)

    async def test_lighting_service_requires_exact_confirmed_command(self):
        owner=SimpleNamespace(lighting_action=AsyncMock(return_value={"status":"prepared"}))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",
            runtime_data=SimpleNamespace(controller_owner=owner))
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),
            data={"entry_id":"manager","command":"prepare"})
        self.assertEqual(await self.handlers["lighting_test"](call),{"status":"prepared"})
        owner.lighting_action.assert_awaited_once_with("admin","prepare")
        owner.lighting_action.reset_mock()
        for data in ({"command":"execute","token":"permit"},{"command":"prepare","token":"permit"},
                     {"command":"review_recovery","event":"evt","observed":0,"confirm":True}):
            call.data={"entry_id":"manager",**data}
            with self.assertRaises(RuntimeError): await self.handlers["lighting_test"](call)
        owner.lighting_action.assert_not_awaited()
        call.data={"entry_id":"manager","command":"execute","token":"permit","confirm":True}
        await self.handlers["lighting_test"](call)
        owner.lighting_action.assert_awaited_once_with("admin","execute",token="permit")

    async def test_automatic_control_requires_exact_confirmed_request(self):
        owner=SimpleNamespace(status=AsyncMock(return_value={"state":"disarmed"}),
            start_automatic=AsyncMock(return_value={"status":"automatic_started"}),
            supervised_action=AsyncMock(return_value={"status":"cancelled"}))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",
            runtime_data=SimpleNamespace(controller_owner=owner))
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),data={})
        handler=self.handlers["automatic_control"]
        for data in ({"command":"start"},{"command":"start","confirm":False},
                     {"command":"start","confirm":True,"target":40},
                     {"command":"start","confirm":True,"actor":"other"},
                     {"command":"resume"},{"command":"resume","confirm":True,"target":28},
                     {"command":"status","target":28},{"command":"unknown","confirm":True}):
            call.data={"entry_id":"manager",**data}
            with self.assertRaises(RuntimeError):
                await handler(call)
        owner.start_automatic.assert_not_awaited()
        owner.supervised_action.assert_not_awaited()
        call.data={"entry_id":"manager","command":"status"}
        self.assertEqual(await handler(call),{"state":"disarmed"})
        owner.status.assert_awaited_once()
        call.data={"entry_id":"manager","command":"start","confirm":True}
        self.assertEqual(await handler(call),{"status":"automatic_started"})
        owner.start_automatic.assert_awaited_once_with("admin")
        call.data={"entry_id":"manager","command":"resume","confirm":True}
        self.assertEqual(await handler(call),{"status":"automatic_started"})
        owner.start_automatic.assert_awaited_with("admin",resume=True)
        call.data={"entry_id":"manager","command":"cancel"}
        result=await handler(call)
        self.assertEqual(result["status"],"cancelled")
        self.assertIn("without a new thermostat command",result["message"])
        owner.supervised_action.assert_awaited_once_with("admin","cancel")

    async def test_local_commissioning_requires_explicit_confirmation_in_each_action(self):
        owner=SimpleNamespace(supervised_action=AsyncMock(return_value={"status":"prepared"}))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",
            runtime_data=SimpleNamespace(controller_owner=owner))
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        for command,fields in (("prepare_local",{"target":35.5}),("execute_local",{"token":"permit"})):
            call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),
                data={"entry_id":"manager","command":command,**fields})
            with self.assertRaises(RuntimeError):
                await self.handlers["supervised_test"](call)
            owner.supervised_action.assert_not_awaited()
        call.data={"entry_id":"manager","command":"prepare_local","target":35.5,"confirm":True}
        await self.handlers["supervised_test"](call)
        owner.supervised_action.assert_awaited_once_with("admin","prepare_local",target=35.5)
        owner.supervised_action.reset_mock()
        call.data={"entry_id":"manager","command":"execute_local","token":"permit","confirm":True}
        await self.handlers["supervised_test"](call)
        owner.supervised_action.assert_awaited_once_with("admin","execute_local",token="permit")

    async def test_local_resume_requires_confirmed_exact_request(self):
        owner=SimpleNamespace(start_automatic=AsyncMock(return_value={"status":"automatic_started"}))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",
            runtime_data=SimpleNamespace(controller_owner=owner))
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        handler=self.handlers["automatic_control"]
        for data in ({"command":"resume_local"},{"command":"resume_local","confirm":False},
                     {"command":"resume_local","confirm":True,"target":28}):
            call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),data={"entry_id":"manager",**data})
            with self.assertRaises(RuntimeError):
                await handler(call)
        owner.start_automatic.assert_not_awaited()
        call.data={"entry_id":"manager","command":"resume_local","confirm":True}
        self.assertEqual(await handler(call),{"status":"automatic_started"})
        owner.start_automatic.assert_awaited_once_with("admin",resume=True,locally_witnessed=True)

    async def test_probe_service_requires_confirmation_in_both_phases(self):
        owner=SimpleNamespace(supervised_action=AsyncMock(return_value={"status":"prepared"}))
        self.lookup.return_value=SimpleNamespace(domain="hottub_manager",state="loaded",
            runtime_data=SimpleNamespace(controller_owner=owner))
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        for command,fields in (("prepare_probe",{"target":28}),("execute_probe",{"token":"permit"})):
            call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),
                data={"entry_id":"manager","command":command,**fields})
            with self.assertRaises(RuntimeError):
                await self.handlers["supervised_test"](call)
            owner.supervised_action.assert_not_awaited()
        call.data={"entry_id":"manager","command":"prepare_probe","target":28,"confirm":True}
        await self.handlers["supervised_test"](call)
        owner.supervised_action.assert_awaited_once_with("admin","prepare_probe",target=28)
        owner.supervised_action.reset_mock()
        call.data={"entry_id":"manager","command":"execute_probe","token":"permit","confirm":True}
        await self.handlers["supervised_test"](call)
        owner.supervised_action.assert_awaited_once_with("admin","execute_probe",token="permit")

    async def test_native_boost_rejected_before_planner_mutation(self):
        observer=SimpleNamespace(session_command=AsyncMock(),
            session_store=SimpleNamespace(state=SimpleNamespace(revision=2)))
        entry=SimpleNamespace(domain="hottub_manager",state="loaded",runtime_data=observer,
                              options={"control_strategy":"native"})
        self.lookup.return_value=entry
        self.hass.auth.async_get_user.return_value=SimpleNamespace(is_admin=True,is_active=True)
        call=SimpleNamespace(context=SimpleNamespace(user_id="admin"),
            data={"entry_id":"manager","command":"boost","revision":1,
                  "booking_id":"current","schedule_revision":4})
        with self.assertRaisesRegex(RuntimeError,"Temporary Boost is not supported by native control"):
            await self.handlers["session_command"](call)
        observer.session_command.assert_not_awaited()
        entry.options={"control_strategy":"optimized"}
        result=await self.handlers["session_command"](call)
        self.assertEqual(result,{"revision":2})
        observer.session_command.assert_awaited_once_with("boost",1,id="current",schedule_revision=4)
