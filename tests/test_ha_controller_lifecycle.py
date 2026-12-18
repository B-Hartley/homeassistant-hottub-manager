"""Exercise actual HA entry lifecycle with isolated platform boundaries."""
import asyncio
import importlib
import sys
import unittest
from types import SimpleNamespace,ModuleType
from unittest.mock import AsyncMock,patch
from custom_components import hottub_manager as integration
from custom_components.hottub_manager.supervised_test import Evidence
from custom_components.hottub_manager.target_program import TargetProgram

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner=SimpleNamespace(close=AsyncMock())
        self.observer=SimpleNamespace(async_config_entry_first_refresh=AsyncMock(),
            begin_shutdown=unittest.mock.Mock(),async_shutdown=AsyncMock())
        self.entry=SimpleNamespace(runtime_data=None,async_on_unload=lambda _:None,
            add_update_listener=lambda _:None)
        self.hass=SimpleNamespace(config_entries=SimpleNamespace(
            async_forward_entry_setups=AsyncMock(),async_unload_platforms=AsyncMock(return_value=True)))
        coordinator=ModuleType("custom_components.hottub_manager.coordinator")
        coordinator.Observer=lambda hass,entry:self.observer
        controller=ModuleType("custom_components.hottub_manager.ha_controller")
        controller.ControllerOwner=lambda hass,entry,*,source_current:self.owner
        source=ModuleType("custom_components.hottub_manager.ha_source")
        source.validate_entry_source=unittest.mock.Mock()
        source.control_source_current=unittest.mock.Mock(return_value=True)
        self.modules=patch.dict(sys.modules,{coordinator.__name__:coordinator,controller.__name__:controller,source.__name__:source})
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

    async def test_first_refresh_failure_retires_coordinator_before_setup_returns(self):
        self.observer.async_config_entry_first_refresh.side_effect=RuntimeError("first refresh failed")
        with self.assertRaisesRegex(RuntimeError,"first refresh failed"):
            await integration.async_setup_entry(self.hass,self.entry)
        self.observer.begin_shutdown.assert_called_once()
        self.observer.async_shutdown.assert_awaited_once()
        self.owner.close.assert_not_awaited()
        self.assertIsNone(self.entry.runtime_data)

    async def test_unload_retires_observer_and_controller_before_optional_bot_wait(self):
        await integration.async_setup_entry(self.hass,self.entry)
        entered,release=asyncio.Event(),asyncio.Event()
        async def close_bot():
            self.observer.begin_shutdown.assert_called_once()
            self.owner.close.assert_awaited_once()
            entered.set()
            await release.wait()
        self.observer.telegram_planner=SimpleNamespace(close=AsyncMock(side_effect=close_bot))
        unload=asyncio.create_task(integration.async_unload_entry(self.hass,self.entry))
        await entered.wait()
        self.hass.config_entries.async_unload_platforms.assert_not_awaited()
        release.set()
        self.assertTrue(await unload)
        self.observer.async_shutdown.assert_awaited_once()
        self.assertIsNone(self.entry.runtime_data)

    async def test_failed_optional_bot_cleanup_still_drains_observer(self):
        await integration.async_setup_entry(self.hass,self.entry)
        self.observer.telegram_planner=SimpleNamespace(close=AsyncMock(side_effect=RuntimeError("bot cleanup")))
        with self.assertRaisesRegex(RuntimeError,"bot cleanup"):
            await integration.async_unload_entry(self.hass,self.entry)
        self.owner.close.assert_awaited_once()
        self.observer.async_shutdown.assert_awaited_once()
        self.hass.config_entries.async_unload_platforms.assert_not_awaited()

    async def test_setup_failure_is_not_hidden_by_cleanup_failure(self):
        self.hass.config_entries.async_forward_entry_setups.side_effect=RuntimeError("platform setup")
        self.owner.close.side_effect=OSError("storage cleanup")
        with self.assertLogs("custom_components.hottub_manager",level="ERROR"):
            with self.assertRaisesRegex(RuntimeError,"platform setup"):
                await integration.async_setup_entry(self.hass,self.entry)
        self.observer.async_shutdown.assert_awaited_once()
        self.assertIsNone(self.entry.runtime_data)

    async def test_waiting_option_listener_does_not_reload_retired_runtime(self):
        await integration.async_setup_entry(self.hass,self.entry)
        self.observer.closed=False
        self.observer.mutation_lock=asyncio.Lock()
        self.observer.loaded_runtime_options={}
        self.observer.settings={}
        self.entry.options={"changed":True}
        self.hass.config_entries.async_reload=AsyncMock()
        await self.observer.mutation_lock.acquire()
        listener=asyncio.create_task(integration._reload_options(self.hass,self.entry))
        await asyncio.sleep(0)
        self.observer.closed=True
        self.observer.mutation_lock.release()
        await listener
        self.hass.config_entries.async_reload.assert_not_awaited()

class OwnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        name="custom_components.hottub_manager.ha_controller"
        storage=ModuleType("homeassistant.helpers.storage")
        storage.Store=lambda *args,**kwargs:AsyncMock()
        journal=ModuleType("custom_components.hottub_manager.actuator_journal")
        self.journal=SimpleNamespace(pending=AsyncMock(return_value=False),
            acknowledged_record=AsyncMock(return_value=None),bind_source=unittest.mock.Mock())
        journal.Journal=lambda *args:self.journal
        frame_module=ModuleType("custom_components.hottub_manager.ha_spa_frames")
        self.frames=object()
        self.frame_factory=unittest.mock.Mock(return_value=self.frames)
        frame_module.create_frame_provider=self.frame_factory
        transport_module=ModuleType("custom_components.hottub_manager.ha_spa_transport")
        self.transport=SimpleNamespace(source_identity="a"*64,
            read=AsyncMock(return_value=SimpleNamespace(available=True,fresh=True,celsius=True)))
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
        self.owner=module.ControllerOwner(object(),SimpleNamespace(entry_id="manager",data={"thermostat":"climate.spa"},options={}),source_current=lambda:True)

    async def test_setup_status_no_physical_transport(self):
        self.assertEqual((await self.owner.status())["state"],"disarmed")
        self.transport_factory.assert_not_called()

    async def test_restored_acknowledgement_is_history_without_automatic_adoption(self):
        record={"operation":"previous","target":38.5,"source":"a"*64}
        self.journal.acknowledged_record.return_value=record
        result=await self.owner.status()
        self.assertEqual(result["state"],"disarmed")
        self.assertEqual(result["last_acknowledged_command"],record)
        self.assertIsNone(result["automatic_demand"])
        self.assertFalse(result["physical_commands_enabled"])
        self.transport_factory.assert_not_called()
        self.journal.pending.return_value=True
        self.assertEqual((await self.owner.status())["state"],"recovery_required")
        self.journal.pending.side_effect=OSError("storage")
        self.assertEqual((await self.owner.status())["state"],"journal_unavailable")
        self.transport_factory.assert_not_called()

    async def test_mappingproxy_config_entry_initializes(self):
        from types import MappingProxyType
        self.owner.entry.data=MappingProxyType(dict(self.owner.entry.data))
        self.owner.entry.options=MappingProxyType(dict(self.owner.entry.options))
        runtime=await self.owner.initialize()
        self.assertIs(runtime,self.owner.runtime)
        self.assertFalse(await runtime.gate.permits())

    async def test_single_dormant_runtime(self):
        a,b=await asyncio.gather(self.owner.initialize(),self.owner.initialize())
        self.assertIs(a,b)
        self.journal.bind_source.assert_called_once_with("a"*64)
        self.frame_factory.assert_called_once_with(self.owner.hass,"climate.spa",follow_replacements=False)
        self.assertFalse(await a.gate.permits())
        with self.assertRaises(ValueError):
            await a.prepare("admin",35.5)
        await self.owner.close()
        self.assertTrue(a.closed)
        self.assertEqual((await self.owner.status())["state"],"closed")
        with self.assertRaises(RuntimeError):
            await self.owner.initialize()

    async def test_explicit_reacceptance_rebuilds_retired_client_without_new_authority(self):
        old_frames=SimpleNamespace(source_replaced=unittest.mock.Mock(return_value=False))
        self.frame_factory.return_value=old_frames
        old=await self.owner.initialize()
        old_frames.source_replaced.return_value=True
        new_frames=SimpleNamespace(source_replaced=unittest.mock.Mock(return_value=False))
        self.frame_factory.return_value=new_frames
        new_transport=SimpleNamespace(source_identity="a"*64,
            read=AsyncMock(return_value=SimpleNamespace(available=True,fresh=True,celsius=True)))
        self.transport_factory.return_value=new_transport
        new=await self.owner.initialize()
        self.assertIsNot(old,new)
        self.assertTrue(old.closed)
        self.assertIs(new.transport,new_transport)
        self.assertIsNone(new.acceptance_proof)
        self.assertIsNone(new.automatic_epoch)
        self.assertFalse(await new.gate.permits())
        self.assertEqual(self.journal.bind_source.call_count,2)
        self.assertEqual((await self.owner.status())["state"],"disarmed")

    async def test_replaced_client_does_not_discard_unresolved_command(self):
        frames=SimpleNamespace(source_replaced=unittest.mock.Mock(return_value=False))
        self.frame_factory.return_value=frames
        old=await self.owner.initialize()
        frames.source_replaced.return_value=True
        self.journal.pending.return_value=True
        with self.assertRaisesRegex(ValueError,"unresolved control operation"):
            await self.owner.initialize()
        self.assertIs(self.owner.runtime,old)
        self.assertFalse(old.closed)
        self.transport_factory.assert_called_once()

    async def test_standby_cannot_wait_forever_on_a_replaced_spa_client(self):
        """A client reload may not be visible as a climate state change."""
        from dataclasses import replace
        from time import monotonic
        import test_ha_automatic_authority as fixtures

        fixture = fixtures.AuthorityTests()
        fixture.setUp()
        fixture.configure_restart()
        self.owner.hass = fixture.hass
        self.owner.entry.options.update(
            fixture.entry.options, supervised_test_enabled=True,
            automatic_acceptance_enabled=True, control_strategy="native",
        )
        program = TargetProgram("climate.spa", monotonic(), 28, 28, "standby", 1, 2, None, "native")
        self.owner.entry.runtime_data = SimpleNamespace(
            current_target_program=AsyncMock(return_value=program),
            target_program_is_current=lambda p: p == program,
            target_program_snapshot=lambda: SimpleNamespace(status="ready", program=program),
            data={"native_program_status": "candidate"}, closed=False, last_update_success=True,
        )
        frames = SimpleNamespace(source_replaced=unittest.mock.Mock(return_value=False))
        self.frame_factory.return_value = frames
        self.journal.acknowledged_record = fixture.journal.acknowledged_record
        self.transport.source_identity = fixture.source
        fresh = await fixture.transport.read()
        self.transport.read.return_value = fresh
        self.transport.set_temperature = AsyncMock()
        runtime = await self.owner.initialize()
        self.owner.automatic_authority.now = lambda: fixture.now
        runtime.evidence = fixture.runtime.evidence
        self.assertTrue(await runtime.prepare_reacceptance("admin"), runtime.reacceptance_blocker)
        self.assertTrue(await self.owner.automatic_authority.review("admin"))
        self.assertTrue(await runtime.arm_automatic("admin", persistent=True))

        # A transient packet loss must wait. A different client object will
        # never deliver another packet to the old pinned reader.
        self.transport.read.return_value = replace(fresh, available=False, fresh=False)
        self.assertEqual((await runtime.run_automatic()).status, "source_paused")
        frames.source_replaced.return_value = True
        self.assertEqual((await runtime.run_automatic()).status, "authorization_changed")
        self.assertIsNone(runtime.automatic_epoch)
        self.transport.set_temperature.assert_not_called()

        self.transport.read.return_value = fresh
        self.frame_factory.return_value = SimpleNamespace(source_replaced=lambda: False)
        successor = await self.owner.initialize()
        self.assertTrue(runtime.closed)
        self.assertIsNone(successor.automatic_epoch)
        self.assertIsNone(successor.acceptance_proof)
        self.transport.set_temperature.assert_not_called()
        self.owner.automatic_authority.now = lambda: fixture.now
        successor.evidence = fixture.runtime.evidence
        self.assertTrue(await successor.prepare_reacceptance("admin"))
        self.assertTrue(await self.owner.automatic_authority.review("admin"))
        self.assertTrue(await successor.arm_automatic("admin", persistent=True))
        self.assertEqual((await successor.run_automatic()).status, "already_set")
        self.transport.set_temperature.assert_not_called()

    async def test_owner_binds_the_observers_synchronous_program_guard(self):
        program=object()
        current=unittest.mock.Mock(return_value=True)
        reader=AsyncMock(return_value=program)
        self.owner.entry.runtime_data=SimpleNamespace(
            current_target_program=reader,target_program_is_current=current)
        runtime=await self.owner.initialize()
        self.assertIs(runtime.program_reader,reader)
        self.assertIs(runtime.program_current,current)
        self.assertTrue(runtime._program_current(program))
        current.assert_called_once_with(program)
        self.assertFalse(await runtime.gate.permits())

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

    async def _prepared_runtime(self):
        from custom_components.hottub_manager.actuator import Reading
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.owner.entry.options["supervised_test_enabled"]=True
        self.transport.read.return_value=Reading(36,26.5,40,.5,True,True,True,native_mode="ready")
        self.transport.set_temperature=AsyncMock()
        self.journal.begin=AsyncMock()
        self.journal.complete=AsyncMock()
        runtime=await self.owner.initialize()
        runtime.evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
        permit=await runtime.prepare("admin",35.5)
        return runtime,permit

    async def test_owner_cancel_revokes_before_waiting_for_execution_lock(self):
        runtime,permit=await self._prepared_runtime()
        entered,release=asyncio.Event(),asyncio.Event()
        async def evidence(actor):
            entered.set()
            await release.wait()
            return Evidence(True,True,True,True,True,True)
        runtime.evidence=evidence
        execute=asyncio.create_task(self.owner.supervised_action("admin","execute",token=permit.token))
        await entered.wait()
        generation=runtime.generation
        cancel=asyncio.create_task(self.owner.supervised_action("admin","cancel"))
        await asyncio.sleep(0)
        self.assertGreater(runtime.generation,generation)
        self.assertFalse(cancel.done())
        release.set()
        self.assertEqual((await execute)["status"],"authorization_changed")
        self.assertEqual((await cancel)["status"],"cancelled")
        self.transport.set_temperature.assert_not_awaited()

    async def test_cancel_during_initialization_survives_cancel_task_cancellation(self):
        from custom_components.hottub_manager.actuator import Reading
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.owner.entry.options["supervised_test_enabled"]=True
        entered,release=asyncio.Event(),asyncio.Event()
        async def read():
            entered.set()
            await release.wait()
            return Reading(36,26.5,40,.5,True,True,True,native_mode="ready")
        self.transport.read.side_effect=read
        initialize=self.owner.initialize
        async def initialize_with_evidence():
            runtime=await initialize()
            runtime.evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
            return runtime
        self.owner.initialize=initialize_with_evidence
        prepare=asyncio.create_task(self.owner.supervised_action("admin","prepare",target=35.5))
        await entered.wait()
        self.assertIsNone(self.owner.runtime)
        cancel=asyncio.create_task(self.owner.supervised_action("admin","cancel"))
        await asyncio.sleep(0)
        self.assertFalse(cancel.done())
        cancel.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await cancel
        release.set()
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            await prepare
        self.assertIsNotNone(self.owner.runtime)
        self.assertIsNone(self.owner.runtime.supervised.permit)
        # An explicit new request after the cancellation can prepare normally.
        result=await self.owner.supervised_action("admin","prepare",target=35.5)
        self.assertEqual(result["status"],"prepared")

    async def test_cancel_invalidates_already_queued_prepare_requests(self):
        runtime,_=await self._prepared_runtime()
        async with self.owner.action_lock:
            prepare=asyncio.create_task(self.owner.supervised_action("admin","prepare",target=35.5))
            await asyncio.sleep(0)
            cancel=asyncio.create_task(self.owner.supervised_action("admin","cancel"))
            await asyncio.sleep(0)
            self.assertIsNone(runtime.supervised.permit)
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            await prepare
        self.assertEqual((await cancel)["status"],"cancelled")
        self.assertIsNone(runtime.supervised.permit)
        self.transport.set_temperature.assert_not_awaited()

    async def test_owner_close_revokes_before_waiting_for_action_lock(self):
        runtime,_=await self._prepared_runtime()
        generation=runtime.generation
        async with self.owner.action_lock:
            close=asyncio.create_task(self.owner.close())
            await asyncio.sleep(0)
            self.assertTrue(self.owner.closed)
            self.assertGreater(runtime.generation,generation)
            self.assertIsNone(runtime.supervised.permit)
            self.assertFalse(close.done())
        await close
        self.assertTrue(runtime.closed)
        self.transport.set_temperature.assert_not_awaited()

    async def test_failed_light_close_still_drains_thermostat_runtime(self):
        runtime,_=await self._prepared_runtime()
        light=SimpleNamespace(revoke=unittest.mock.Mock(),
            close=AsyncMock(side_effect=OSError("light cleanup failed")))
        self.owner.light_owner=light
        with self.assertRaisesRegex(OSError,"light cleanup failed"):
            await self.owner.close()
        light.revoke.assert_called_once()
        light.close.assert_awaited_once()
        self.assertTrue(self.owner.closed)
        self.assertTrue(runtime.closed)
        self.assertIsNone(runtime.supervised.permit)
        self.transport.set_temperature.assert_not_awaited()

    async def test_cancelled_light_close_still_drains_thermostat_runtime(self):
        runtime,_=await self._prepared_runtime()
        entered=asyncio.Event()
        async def close_light():
            entered.set()
            await asyncio.Event().wait()
        light=SimpleNamespace(revoke=unittest.mock.Mock(),close=AsyncMock(side_effect=close_light))
        self.owner.light_owner=light
        close=asyncio.create_task(self.owner.close())
        await entered.wait()
        close.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await close
        self.assertTrue(self.owner.closed)
        self.assertTrue(runtime.closed)
        self.assertIsNone(runtime.supervised.permit)
        self.transport.set_temperature.assert_not_awaited()

    async def test_lighting_cancel_revokes_before_waiting_for_outer_action_lock(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        light=SimpleNamespace(cancel_pending=unittest.mock.Mock(),
                              cancel=AsyncMock(return_value={"status":"cancelled"}))
        self.owner.light_owner=light
        async with self.owner.action_lock:
            cancel=asyncio.create_task(self.owner.lighting_action("admin","cancel"))
            await asyncio.sleep(0)
            light.cancel_pending.assert_called_once()
            self.assertFalse(cancel.done())
            light.cancel.assert_not_awaited()
        self.assertEqual(await cancel,{"status":"cancelled"})
        light.cancel.assert_awaited_once()

    async def test_lighting_cancel_invalidates_queued_prepare_without_existing_owner(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        light=SimpleNamespace(prepare=AsyncMock(return_value={"status":"prepared","token":"new"}),
            cancel_pending=unittest.mock.Mock(),cancel=AsyncMock(return_value={"status":"cancelled"}))
        def lighting():
            self.owner.light_owner=light
            return light
        self.owner.lighting=unittest.mock.Mock(side_effect=lighting)
        async with self.owner.action_lock:
            prepare=asyncio.create_task(self.owner.lighting_action("admin","prepare"))
            await asyncio.sleep(0)
            cancel=asyncio.create_task(self.owner.lighting_action("admin","cancel"))
            await asyncio.sleep(0)
            self.assertIsNone(self.owner.light_owner)
            cancel.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancel
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            await prepare
        self.owner.lighting.assert_not_called()
        light.prepare.assert_not_awaited()
        # A later explicit request belongs to the new generation.
        self.assertEqual((await self.owner.lighting_action("admin","prepare"))["status"],"prepared")
        light.prepare.assert_awaited_once()

    async def test_lighting_cancel_during_admin_lookup_prevents_owner_creation(self):
        entered,release=asyncio.Event(),asyncio.Event()
        calls=0
        async def admin(actor):
            nonlocal calls
            calls+=1
            if calls==1:
                entered.set()
                await release.wait()
            return SimpleNamespace(is_admin=True,is_active=True)
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(async_get_user=AsyncMock(side_effect=admin)))
        self.owner.lighting=unittest.mock.Mock(return_value=SimpleNamespace(
            prepare=AsyncMock(return_value={"status":"prepared","token":"late"})))
        prepare=asyncio.create_task(self.owner.lighting_action("admin","prepare"))
        await entered.wait()
        cancel=asyncio.create_task(self.owner.lighting_action("admin","cancel"))
        await asyncio.sleep(0)
        cancel.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await cancel
        release.set()
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            await prepare
        self.owner.lighting.assert_not_called()

    async def test_lighting_prepare_result_is_withheld_after_cancellation(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        entered,release=asyncio.Event(),asyncio.Event()
        light=SimpleNamespace(permit=None,cancel=AsyncMock(return_value={"status":"cancelled"}))
        async def prepare_light(actor):
            entered.set()
            await release.wait()
            light.permit="late"
            return {"status":"prepared","token":"late"}
        light.prepare=AsyncMock(side_effect=prepare_light)
        light.cancel_pending=unittest.mock.Mock(side_effect=lambda:setattr(light,"permit",None))
        self.owner.light_owner=light
        prepare=asyncio.create_task(self.owner.lighting_action("admin","prepare"))
        await entered.wait()
        cancel=asyncio.create_task(self.owner.lighting_action("admin","cancel"))
        await asyncio.sleep(0)
        light.cancel_pending.assert_called_once()
        cancel.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await cancel
        release.set()
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            await prepare
        self.assertIsNone(light.permit)

    async def test_unauthorized_lighting_cancel_cannot_revoke_another_actor(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=False,is_active=True))))
        light=SimpleNamespace(cancel_pending=unittest.mock.Mock(),cancel=AsyncMock())
        self.owner.light_owner=light
        with self.assertRaises(PermissionError):
            await self.owner.lighting_action("ordinary","cancel")
        light.cancel_pending.assert_not_called()
        light.cancel.assert_not_awaited()

    async def test_final_write_guard_tracks_current_permit_options_and_revocation(self):
        runtime,permit=await self._prepared_runtime()
        guard=self.transport_factory.call_args.kwargs["write_guard"]
        self.assertFalse(guard())
        runtime.active_generation=runtime.generation
        runtime.supervised.executing=permit
        self.assertTrue(guard())
        self.owner.entry.options["net_rate"]=3
        self.assertFalse(guard())
        del self.owner.entry.options["net_rate"]
        self.assertTrue(guard())
        runtime.revoke()
        self.assertFalse(guard())

    async def _automatic_fixture(self):
        import test_ha_automatic_authority as fixtures
        fixture=fixtures.AuthorityTests()
        fixture.setUp()
        await fixture.supervised()
        self.owner.runtime=fixture.runtime
        self.owner.automatic_authority=fixture.authority
        self.owner.hass=fixture.hass
        self.owner.entry.options["supervised_test_enabled"]=True
        self.owner.entry.options["automatic_acceptance_enabled"]=True
        self.owner.hass.async_create_background_task=lambda work,name:asyncio.create_task(work,name=name)
        self.addAsyncCleanup(self.owner.close)
        return fixture

    async def test_owner_start_requires_supervised_pass_and_never_builds_transport(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_disabled")
        self.owner.entry.options["supervised_test_enabled"]=True
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_disabled")
        self.owner.entry.options["automatic_acceptance_enabled"]=True
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"supervised_test_required")
        self.transport_factory.assert_not_called()
        self.assertIsNone(self.owner.automatic_task)

    async def test_owner_automatic_start_serializes_and_cancel_drains(self):
        fixture=await self._automatic_fixture()
        entered,resume=asyncio.Event(),asyncio.Event()
        async def save():
            entered.set()
            await resume.wait()
        fixture.journal.after_begin=save
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_started")
        await asyncio.wait_for(entered.wait(),1)
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"driver_already_running")
        with self.assertRaisesRegex(RuntimeError,"Stop automatic"):
            await self.owner.supervised_action("admin","prepare",target=35)
        task=asyncio.create_task(self.owner.supervised_action("admin","cancel"))
        await asyncio.sleep(0)
        self.assertFalse(fixture.authority.reviewed)
        self.assertIsNone(fixture.runtime.automatic_epoch)
        resume.set()
        self.assertEqual((await asyncio.wait_for(task,1))["status"],"cancelled")
        self.assertTrue(self.owner.automatic_task.done())
        self.assertEqual(fixture.transport.sent,[35.5])
        self.assertEqual(fixture.journal.completed,["acknowledged","not_sent"])

    async def test_owner_close_revokes_an_automatic_task_before_first_tick(self):
        fixture=await self._automatic_fixture()
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_started")
        await self.owner.close()
        self.assertTrue(self.owner.automatic_task.done())
        self.assertTrue(fixture.runtime.closed)
        self.assertFalse(fixture.authority.reviewed)
        self.assertEqual(fixture.transport.sent,[35.5])

    async def test_scheduler_creation_failure_disarms(self):
        fixture=await self._automatic_fixture()
        def failed(work,name):
            raise RuntimeError("Task creation failed")
        self.owner.hass.async_create_background_task=failed
        with self.assertRaisesRegex(RuntimeError,"Task creation failed"):
            await self.owner.start_automatic("admin")
        self.assertFalse(fixture.authority.reviewed)
        self.assertIsNone(fixture.runtime.automatic_epoch)
        self.assertEqual(fixture.transport.sent,[35.5])

    async def test_cancelled_background_task_does_not_prevent_owner_close(self):
        fixture=await self._automatic_fixture()
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_started")
        self.owner.automatic_task.cancel()
        await asyncio.gather(self.owner.automatic_task,return_exceptions=True)
        await self.owner.close()
        self.assertTrue(fixture.runtime.closed)
        self.assertFalse(fixture.authority.reviewed)
        self.assertEqual(fixture.transport.sent,[35.5])

    async def test_automatic_opt_in_and_status_are_separate_from_supervised_testing(self):
        self.owner.entry.options["supervised_test_enabled"]=True
        report=await self.owner.status()
        self.assertFalse(report["automatic_controller"]["enabled"])
        self.assertFalse(report["physical_commands_enabled"])
        self.owner.entry.options["automatic_acceptance_enabled"]=True
        report=await self.owner.status()
        self.assertTrue(report["automatic_controller"]["enabled"])
        self.assertFalse(report["physical_commands_enabled"])
        self.assertFalse(report["automatic_controller"]["supervised_pass_available"])
        self.transport_factory.assert_not_called()

    async def test_status_distinguishes_armed_scheduler_from_cancelled_control(self):
        fixture=await self._automatic_fixture()
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"automatic_started")
        report=await self.owner.status()
        self.assertEqual(report["state"],"automatic_armed")
        self.assertTrue(report["physical_commands_enabled"])
        self.assertTrue(report["automatic_controller"]["armed"])
        await self.owner.supervised_action("admin","cancel")
        report=await self.owner.status()
        self.assertEqual(report["state"],"disarmed")
        self.assertFalse(report["physical_commands_enabled"])
        self.assertFalse(report["automatic_controller"]["armed"])

    async def test_explicit_native_resume_checks_stored_review_before_transport(self):
        self.owner.hass=SimpleNamespace(auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.owner.entry.options.update(supervised_test_enabled=True,
            automatic_acceptance_enabled=True,control_strategy="native")
        self.owner.restart_review=SimpleNamespace(async_load=AsyncMock(return_value=None))
        self.assertEqual((await self.owner.start_automatic("admin",resume=True))["status"],
                         "restart_review_required")
        self.transport_factory.assert_not_called()

    async def test_native_acceptance_records_review_and_can_explicitly_resume_from_standby(self):
        from custom_components.hottub_manager.restart_review import matches_review
        from dataclasses import replace
        fixture=await self._automatic_fixture()
        fixture.runtime.strategy="native"
        fixture.authority.source=fixture.transport.source_identity="a"*64
        fixture.authority.proof_reader=lambda:fixture.runtime.acceptance_proof
        fixture.program=replace(fixture.program,strategy="native")
        self.owner.entry.options["control_strategy"]="native"
        self.owner.restart_review=SimpleNamespace(async_save=AsyncMock(),async_load=AsyncMock())
        result=await self.owner.start_automatic("admin")
        self.assertEqual(result,{"status":"automatic_started","restart_review_saved":True})
        receipt=self.owner.restart_review.async_save.await_args.args[0]
        self.assertTrue(matches_review(receipt,"admin","a"*64,self.owner.entry.data,self.owner.entry.options))
        await self.owner.supervised_action("admin","cancel")
        fixture.transport.target=28
        fixture.states["climate.spa"].attributes["temperature"]=28
        fixture.program=replace(fixture.program,before=28,target=28,reason="standby",booking=None)
        fixture.journal.acknowledged_record=AsyncMock(return_value={"source":"a"*64,
            "target":28,"operation":"standby"})
        self.owner.restart_review.async_load.return_value=receipt
        sent=list(fixture.transport.sent)
        self.assertEqual((await self.owner.start_automatic("admin",resume=True))["status"],"automatic_started")
        self.assertEqual(fixture.transport.sent,sent)
        self.assertIsNone(fixture.runtime.supervised_pass)
        await self.owner.supervised_action("admin","cancel")

    async def test_local_resume_uses_same_prior_receipt_and_current_standby(self):
        from custom_components.hottub_manager.restart_review import review_record
        from custom_components.hottub_manager.supervised_test import Evidence
        from dataclasses import replace
        fixture=await self._automatic_fixture()
        fixture.runtime.strategy="native"
        fixture.authority.source=fixture.transport.source_identity="a"*64
        fixture.authority.proof_reader=lambda:fixture.runtime.acceptance_proof
        self.owner.entry.options["control_strategy"]="native"
        fixture.transport.target=28
        fixture.states["climate.spa"].attributes["temperature"]=28
        fixture.program=replace(fixture.program,strategy="native",before=28,target=28,reason="standby",booking=None)
        fixture.journal.acknowledged_record=AsyncMock(return_value={"source":"a"*64,
            "target":28,"operation":"standby"})
        fixture.runtime.evidence=AsyncMock(return_value=Evidence(True,True,True,False,False,True))
        fixture.runtime.local_evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
        receipt=review_record("admin","a"*64,self.owner.entry.data,self.owner.entry.options)
        self.owner.restart_review=SimpleNamespace(async_load=AsyncMock(return_value=receipt))
        sent=list(fixture.transport.sent)
        self.assertEqual((await self.owner.start_automatic("admin",resume=True))["status"],"standby_reacceptance_blocked")
        fixture.runtime.local_evidence.assert_not_awaited()
        self.assertEqual((await self.owner.start_automatic("admin",resume=True,locally_witnessed=True))["status"],"automatic_started")
        fixture.runtime.local_evidence.assert_awaited_once_with("admin")
        self.assertEqual(fixture.transport.sent,sent)
        await self.owner.supervised_action("admin","cancel")

    async def test_owner_resume_local_reuses_prior_acknowledged_heating_setpoint(self):
        from custom_components.hottub_manager.restart_review import review_record
        from custom_components.hottub_manager.supervised_test import Evidence
        from dataclasses import replace
        fixture=await self._automatic_fixture()
        fixture.runtime.strategy="native"
        fixture.authority.source=fixture.transport.source_identity="a"*64
        fixture.authority.proof_reader=lambda:fixture.runtime.acceptance_proof
        self.owner.entry.options["control_strategy"]="native"
        fixture.transport.target=38.5
        fixture.states["climate.spa"].attributes["temperature"]=38.5
        fixture.program=replace(fixture.program,strategy="native",before=38.5,target=38.5,
                                reason="planned_preheat",booking="booking")
        fixture.journal.acknowledged_record=AsyncMock(return_value={"source":"a"*64,
            "target":38.5,"operation":"previous-heat"})
        fixture.runtime.local_evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
        receipt=review_record("admin","a"*64,self.owner.entry.data,self.owner.entry.options)
        self.owner.restart_review=SimpleNamespace(async_load=AsyncMock(return_value=receipt))
        sent=list(fixture.transport.sent)
        result=await self.owner.start_automatic("admin",resume=True,locally_witnessed=True)
        self.assertEqual(result["status"],"automatic_started")
        self.assertIsNone(fixture.runtime.supervised_pass)
        self.assertEqual(fixture.transport.sent,sent)
        await self.owner.supervised_action("admin","cancel")

    async def test_probe_does_not_commission_automatic_controller(self):
        from dataclasses import replace
        fixture=await self._automatic_fixture()
        self.owner.entry.options["control_strategy"]="native"
        fixture.runtime.strategy="native"
        fixture.runtime.local_evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
        initial=replace(await fixture.transport.read(),thermal_supported=True,
                        heating=False,pump1="Off",pump2="Off",circulation=False)
        fixture.transport.read=AsyncMock(return_value=initial)
        fixture.transport.set_temperature=AsyncMock()
        p=await self.owner.supervised_action("admin","prepare_probe",target=initial.target)
        self.assertEqual(p["status"],"prepared")
        result=await self.owner.supervised_action("admin","execute_probe",token=p["token"])
        self.assertEqual(result["status"],"setpoint_unchanged")
        from time import monotonic
        observation=self.owner.measurement_observation.summary(monotonic())
        self.assertEqual(observation["measurement_observation_status"],"observing")
        self.assertEqual(observation["measurement_observation_target"],initial.target)
        fixture.transport.set_temperature.assert_awaited_once_with(initial.target,
            expected_before=initial.target,require_native=True,require_idle=True)
        self.assertIsNone(fixture.runtime.supervised_pass)
        self.assertIsNone(fixture.runtime.automatic_epoch)
        self.assertEqual((await self.owner.start_automatic("admin"))["status"],"supervised_test_required")

        await self.owner.supervised_action("admin","cancel")
        self.assertEqual(self.owner.measurement_observation.summary(monotonic())["measurement_observation_status"],"observation_interrupted")
