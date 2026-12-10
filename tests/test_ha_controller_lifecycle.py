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
        frames=AsyncMock(return_value=Frame(1,monotonic(),36,26.5,40,True,"Celsius","High",native_mode="ready"))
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

    async def test_full_owner_supervised_path_uses_real_evidence_and_single_write(self):
        from datetime import datetime,timezone
        from custom_components.hottub_manager.actuator import Reading
        now=datetime.now(timezone.utc)
        def state(value,**attrs):
            return SimpleNamespace(state=value,attributes={"source_updated_at":now.isoformat(),**attrs})
        self.owner.hass=SimpleNamespace(states={
            "climate.spa":state("off",temperature=36),
            "automation.writer":state("off",current=0),
            "binary_sensor.outage":state("off"),
            "binary_sensor.down":state("off"),
            "binary_sensor.people":state("off"),
            "sensor.lid":state("closed"),
        },auth=SimpleNamespace(async_get_user=AsyncMock(
            return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.owner.entry.options.update(supervised_test_enabled=True,
            commissioning_inventory_reviewed=True,commissioning_writers=["automation.writer"],
            outage_entity="binary_sensor.outage",power_down_entity="binary_sensor.down",
            activity_bindings={"people":"binary_sensor.people","lid":"sensor.lid"})
        self.transport.read.return_value=Reading(36,26.5,40,.5,True,True,True,"Off","Off","ready")
        async def send(target,*,expected_before=None):
            self.assertEqual(expected_before,36)
            self.transport.read.return_value=Reading(target,26.5,40,.5,True,True,True,"Off","Off","ready")
        self.transport.set_temperature=AsyncMock(side_effect=send)
        async def readback(operation,target):
            return await self.transport.read()
        self.transport.wait_readback=AsyncMock(side_effect=readback)
        self.journal.begin=AsyncMock()
        self.journal.complete=AsyncMock()
        util=ModuleType("homeassistant.util")
        dt=ModuleType("homeassistant.util.dt")
        dt.now=lambda:now
        util.dt=dt
        with patch.dict(sys.modules,{util.__name__:util,dt.__name__:dt}):
            permit=await self.owner.supervised_action("admin","prepare",target=35.5)
            self.assertEqual(permit["status"],"prepared")
            self.transport.set_temperature.assert_not_awaited()
            wrong=await self.owner.supervised_action("other","execute",token=permit["token"])
            self.assertEqual(wrong["status"],"invalid_permit")
            self.owner.hass.states["automation.writer"].state="on"
            denied=await self.owner.supervised_action("admin","execute",token=permit["token"])
            self.assertEqual(denied["status"],"authorization_changed")
            self.transport.set_temperature.assert_not_awaited()
            self.owner.hass.states["automation.writer"].state="off"
            permit=await self.owner.supervised_action("admin","prepare",target=35.5)
            self.owner.entry.options["supervised_test_enabled"]=False
            with self.assertRaises(ValueError):
                await self.owner.supervised_action("admin","execute",token=permit["token"])
            self.owner.entry.options["supervised_test_enabled"]=True
            # Simulate an unrelated runtime option change while the entry reloads.
            self.owner.entry.options["net_rate"]=3
            denied=await self.owner.supervised_action("admin","execute",token=permit["token"])
            self.assertEqual(denied["status"],"authorization_changed")
            self.transport.set_temperature.assert_not_awaited()
            del self.owner.entry.options["net_rate"]
            permit=await self.owner.supervised_action("admin","prepare",target=35.5)
            result=await self.owner.supervised_action("admin","execute",token=permit["token"])
            self.assertEqual(result["status"],"acknowledged")
            self.transport.set_temperature.assert_awaited_once_with(35.5,expected_before=36)
            self.journal.begin.assert_awaited_once()
            self.journal.complete.assert_awaited_once()
            self.assertEqual((await self.owner.supervised_action("admin","execute",token=permit["token"]))["status"],"invalid_permit")
            self.assertFalse(await self.owner.runtime.gate.permits())
