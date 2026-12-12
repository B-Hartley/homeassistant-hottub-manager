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
            config_entries=SimpleNamespace(async_get_entry=self.lookup,async_entries=self.lookup))
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(module)
            module.register(self.hass)

    async def test_all_service_handlers_reject_inactive_or_unauthenticated_contexts(self):
        self.assertEqual(set(self.handlers),{"supervised_test","maintenance_command","history_import",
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
