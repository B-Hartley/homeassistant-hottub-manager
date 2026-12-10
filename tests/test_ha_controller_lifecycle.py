"""Exercise actual HA entry lifecycle with isolated platform boundaries."""
import asyncio
import importlib
import sys
import unittest
from types import SimpleNamespace,ModuleType
from unittest.mock import AsyncMock,patch
from custom_components import hottub_manager as integration

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner=SimpleNamespace(close=AsyncMock())
        self.observer=SimpleNamespace(async_config_entry_first_refresh=AsyncMock())
        self.entry=SimpleNamespace(runtime_data=None,async_on_unload=lambda _:None,
            add_update_listener=lambda _:None)
        self.hass=SimpleNamespace(config_entries=SimpleNamespace(
            async_forward_entry_setups=AsyncMock(),async_unload_platforms=AsyncMock(return_value=True)))
        coordinator=ModuleType("custom_components.hottub_manager.coordinator")
        coordinator.Observer=lambda hass,entry:self.observer
        controller=ModuleType("custom_components.hottub_manager.ha_controller")
        controller.ControllerOwner=lambda hass,entry:self.owner
        self.modules=patch.dict(sys.modules,{coordinator.__name__:coordinator,controller.__name__:controller})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    async def test_setup_owns_controller_and_unload_closes_first(self):
        self.assertTrue(await integration.async_setup_entry(self.hass,self.entry))
        self.assertIs(self.entry.runtime_data,self.observer)
        self.assertIs(self.observer.controller_owner,self.owner)
        self.owner.close.assert_not_awaited()
        async def unload(*args):
            self.owner.close.assert_awaited_once()
            return True
        self.hass.config_entries.async_unload_platforms.side_effect=unload
        self.assertTrue(await integration.async_unload_entry(self.hass,self.entry))

    async def test_failed_platform_setup_closes_owner(self):
        self.hass.config_entries.async_forward_entry_setups.side_effect=RuntimeError("setup failure")
        with self.assertRaises(RuntimeError):
            await integration.async_setup_entry(self.hass,self.entry)
        self.owner.close.assert_awaited_once()

    async def test_failed_platform_unload_stays_closed(self):
        await integration.async_setup_entry(self.hass,self.entry)
        self.hass.config_entries.async_unload_platforms.return_value=False
        self.assertFalse(await integration.async_unload_entry(self.hass,self.entry))
        self.owner.close.assert_awaited_once()

class OwnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        name="custom_components.hottub_manager.ha_controller"
        storage=ModuleType("homeassistant.helpers.storage")
        storage.Store=lambda *args:object()
        journal=ModuleType("custom_components.hottub_manager.actuator_journal")
        self.journal=SimpleNamespace(pending=AsyncMock(return_value=False))
        journal.Journal=lambda *args:self.journal
        frame_module=ModuleType("custom_components.hottub_manager.ha_spa_frames")
        self.frames=object()
        self.frame_factory=unittest.mock.Mock(return_value=self.frames)
        frame_module.create_frame_provider=self.frame_factory
        transport_module=ModuleType("custom_components.hottub_manager.ha_spa_transport")
        self.transport=SimpleNamespace(read=AsyncMock(return_value=SimpleNamespace(available=True,fresh=True,celsius=True)))
        self.transport_factory=unittest.mock.Mock(return_value=self.transport)
        transport_module.create_transport=self.transport_factory
        with patch.dict(sys.modules,{m.__name__:m for m in (storage,journal,frame_module,transport_module)}):
            previous=sys.modules.pop(name,None)
            try:
                module=importlib.import_module(name)
            finally:
                sys.modules.pop(name,None)
                if previous is not None:
                    sys.modules[name]=previous
        self.owner=module.ControllerOwner(object(),SimpleNamespace(entry_id="manager",data={"thermostat":"climate.spa"},options={}))

    async def test_setup_status_no_physical_transport(self):
        self.assertEqual((await self.owner.status())["state"],"disarmed")
        self.transport_factory.assert_not_called()
        self.journal.pending.return_value=True
        self.assertEqual((await self.owner.status())["state"],"recovery_required")
        self.journal.pending.side_effect=OSError("storage")
        self.assertEqual((await self.owner.status())["state"],"journal_unavailable")
        self.transport_factory.assert_not_called()

    async def test_single_dormant_runtime(self):
        a,b=await asyncio.gather(self.owner.initialize(),self.owner.initialize())
        self.assertIs(a,b)
        self.frame_factory.assert_called_once_with(self.owner.hass,"climate.spa",follow_replacements=False)
        self.assertFalse(await a.gate.permits())
        with self.assertRaises(ValueError):
            await a.prepare("admin",35.5)
        await self.owner.close()
        self.assertTrue(a.closed)
        self.assertEqual((await self.owner.status())["state"],"closed")
        with self.assertRaises(RuntimeError):
            await self.owner.initialize()

    async def test_unavailable_source_does_not_create_runtime(self):
        self.transport.read.return_value.available=False
        with self.assertRaises(ValueError):
            await self.owner.initialize()
        self.assertIsNone(self.owner.runtime)
        self.assertEqual((await self.owner.status())["state"],"disarmed")

    async def test_diagnostics_never_constructs_transport(self):
        from datetime import datetime,timezone
        from time import monotonic
        from custom_components.hottub_manager.spa_transport import Frame
        self.owner.hass=SimpleNamespace(states={"climate.spa":SimpleNamespace(
            state="off",attributes={"temperature":36})},auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        frames=AsyncMock(return_value=Frame(1,monotonic(),36,26.5,40,True,"Celsius","High"))
        self.frame_factory.return_value=frames
        result=await self.owner.diagnostics("admin",lambda:datetime.now(timezone.utc))
        self.assertEqual(result["checks"]["physical"],[])
        self.assertTrue(result["checks"]["writers"])
        self.assertFalse(result["all_checks_clear"])
        self.assertFalse(result["physical_commands_enabled"])
        self.transport_factory.assert_not_called()
        self.assertIsNone(self.owner.runtime)
        await self.owner.close()
        result=await self.owner.diagnostics("admin",lambda:datetime.now(timezone.utc))
        self.assertIn("Controller closed",result["checks"]["controller"])

    async def test_supervised_action_disabled_by_default(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        for command,data in (("prepare",{"target":35.5}),("execute",{"token":"old"})):
            with self.assertRaisesRegex(ValueError,"disabled"):
                await self.owner.supervised_action("admin",command,**data)
        self.transport_factory.assert_not_called()

    async def test_supervised_action_requires_active_admin_even_for_cancel(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=False))))
        self.owner.entry.options["supervised_test_enabled"]=True
        with self.assertRaises(PermissionError):
            await self.owner.supervised_action("admin","prepare",target=35.5)
        with self.assertRaises(PermissionError):
            await self.owner.supervised_action("admin","cancel")
        self.transport_factory.assert_not_called()

    async def test_enabled_action_cannot_execute_old_token_without_runtime(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.owner.entry.options["supervised_test_enabled"]=True
        result=await self.owner.supervised_action("admin","execute",token="old")
        self.assertEqual(result["status"],"invalid_permit")
        self.transport_factory.assert_not_called()
