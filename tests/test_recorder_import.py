"""Exercise the real import orchestration with isolated HA/Recorder boundaries."""
import asyncio
from contextlib import contextmanager
import importlib.util
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.hottub_manager.learning import Episode


class RecorderImportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        names=("homeassistant","homeassistant.components",
               "homeassistant.components.recorder","homeassistant.util","homeassistant.util.dt")
        modules={name:ModuleType(name) for name in names}
        for name,module in modules.items():
            parent,_,child=name.rpartition(".")
            if parent in modules:
                setattr(modules[parent],child,module)
        self.hass=SimpleNamespace()
        self.recorder=SimpleNamespace(async_add_executor_job=AsyncMock(side_effect=lambda fn:fn()))
        self.history=SimpleNamespace(get_significant_states=Mock(return_value={}))
        modules["homeassistant.components.recorder"].get_instance=lambda hass:self.recorder
        modules["homeassistant.components.recorder"].history=self.history
        modules["homeassistant.util.dt"].utcnow=lambda:datetime(2026,12,11,12,tzinfo=timezone.utc)
        path=Path(__file__).resolve().parents[1]/"custom_components/hottub_manager/recorder_import.py"
        spec=importlib.util.spec_from_file_location(
            "custom_components.hottub_manager._recorder_import_test",path)
        self.module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(self.module)
        self.entry=SimpleNamespace(data={"thermostat":"climate.spa","outside":"sensor.outside",
            "learn_from_mode":True},options={"activity_bindings":{"lid":"sensor.lid","jets":"switch.jets"}})
        self.old=[Episode(38,37,10,4,False,"closed")]*3+[Episode(36,38,10,1,True,"closed")]*3
        self.new=[Episode(38,37,10,3,False,"closed")]*3+[Episode(36,38,10,1,True,"closed")]*3
        self.cal=SimpleNamespace(lock=asyncio.Lock(),episodes=list(self.old),imported=True)
        async def save(episodes,imported):
            self.cal.episodes=list(episodes)
            self.cal.imported=imported
        self.cal.save_locked=AsyncMock(side_effect=save)
        self.observer=SimpleNamespace(entry=self.entry,calibration=self.cal,
            collector=SimpleNamespace(reset=Mock()),async_request_refresh=AsyncMock(),closed=False)
        def ensure_active():
            if self.observer.closed:
                raise ValueError("Hot Tub Manager is unloading")
        @contextmanager
        def operation():
            ensure_active()
            yield
        self.observer.ensure_active=ensure_active
        self.observer.operation=operation
        self.entry.runtime_data=self.observer

    async def call(self,replace=False,dry=True):
        return await self.module.import_history(self.hass,self.observer,3,replace,dry_run=dry)

    def assert_no_import(self):
        self.cal.save_locked.assert_not_awaited()
        self.observer.collector.reset.assert_not_called()
        self.observer.async_request_refresh.assert_not_awaited()

    async def test_preview_existing_model_without_replacement(self):
        with patch.object(self.module,"query_history",return_value=(self.new,{"history_method":"strict_replay"})):
            result=await self.call()
        self.assertEqual(result["status"],"preview")
        self.assertEqual(result["imported"],0)
        self.assertEqual(result["candidate_count"],6)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["history_method"],"strict_replay")
        self.assertEqual(result["comparison"]["existing"]["episode_count"],6)
        self.assertGreater(result["comparison"]["difference"]["loss"],0)
        self.assertEqual(self.cal.episodes,self.old)
        self.assertTrue(self.cal.imported)
        self.assert_no_import()

    async def test_preview_wins_over_replace_flag_and_warns_on_loss(self):
        with patch.object(self.module,"query_history",return_value=([self.new[0]],{})):
            result=await self.call(replace=True)
        self.assertIn("replacement_would_lose_loss",result["comparison"]["warnings"])
        self.assertIn("replacement_would_lose_gain",result["comparison"]["warnings"])
        self.assertEqual(self.cal.episodes,self.old)
        self.assert_no_import()

    async def test_no_data_uses_real_query_and_preserves_storage(self):
        result=await self.call(replace=True,dry=False)
        self.assertEqual(result["status"],"no_qualified_episodes")
        self.assertEqual(result["candidate_count"],0)
        self.assertEqual(result["comparison"]["existing"]["episode_count"],6)
        self.history.get_significant_states.assert_called_once()
        self.assertEqual(self.cal.episodes,self.old)
        self.assert_no_import()

    async def test_explicit_replacement_saves_once_then_refreshes(self):
        with patch.object(self.module,"query_history",return_value=(self.new,{})):
            result=await self.call(replace=True,dry=False)
        self.assertEqual(result["status"],"imported")
        self.assertEqual(result["imported"],6)
        self.assertFalse(result["dry_run"])
        self.cal.save_locked.assert_awaited_once_with(self.new,True)
        self.observer.collector.reset.assert_called_once()
        self.observer.async_request_refresh.assert_awaited_once()
        self.assertEqual(self.cal.episodes,self.new)

    async def test_existing_import_needs_explicit_replacement(self):
        with self.assertRaisesRegex(ValueError,"already contains"):
            await self.call(dry=False)
        self.recorder.async_add_executor_job.assert_not_awaited()
        self.assert_no_import()

    async def test_query_does_not_hold_learning_lock_and_conflict_blocks_write(self):
        def query(*args):
            self.assertFalse(self.cal.lock.locked())
            self.cal.episodes.append(self.new[0])
            return self.new,{}
        with patch.object(self.module,"query_history",side_effect=query):
            with self.assertRaisesRegex(ValueError,"Calibration changed"):
                await self.call(replace=True,dry=False)
        self.assertEqual(len(self.cal.episodes),7)
        self.assert_no_import()

    async def test_preview_compares_latest_model_after_concurrent_learning(self):
        def query(*args):
            self.cal.episodes.append(self.new[0])
            return self.new,{}
        with patch.object(self.module,"query_history",side_effect=query):
            result=await self.call()
        self.assertEqual(result["comparison"]["existing"]["episode_count"],7)
        self.assert_no_import()

    async def test_changed_bindings_and_runtime_block_import(self):
        for change in ("binding","runtime"):
            self.entry.runtime_data=self.observer
            self.entry.data["outside"]="sensor.outside"
            def query(*args):
                if change=="binding":
                    self.entry.data["outside"]="sensor.new"
                else:
                    self.entry.runtime_data=object()
                return self.new,{}
            with patch.object(self.module,"query_history",side_effect=query):
                with self.assertRaisesRegex(ValueError,"sources changed"):
                    await self.call(replace=True,dry=False)
        self.assert_no_import()

    async def test_unload_during_query_rejects_result_even_with_same_runtime_pointer(self):
        def query(*args):
            self.observer.closed=True
            return self.new,{}
        with patch.object(self.module,"query_history",side_effect=query):
            with self.assertRaisesRegex(ValueError,"unloading"):
                await self.call(replace=True,dry=False)
        self.assertIs(self.entry.runtime_data,self.observer)
        self.assertEqual(self.cal.episodes,self.old)
        self.assert_no_import()

    async def test_closed_observer_does_not_start_query(self):
        self.observer.closed=True
        with self.assertRaisesRegex(ValueError,"unloading"):
            await self.call()
        self.recorder.async_add_executor_job.assert_not_awaited()
        self.assert_no_import()

    async def test_unload_during_committed_save_does_not_schedule_refresh(self):
        async def save(episodes,imported):
            self.cal.episodes=list(episodes)
            self.cal.imported=imported
            self.observer.closed=True
        self.cal.save_locked.side_effect=save
        with patch.object(self.module,"query_history",return_value=(self.new,{})):
            result=await self.call(replace=True,dry=False)
        self.assertEqual(result["status"],"imported")
        self.cal.save_locked.assert_awaited_once()
        self.observer.async_request_refresh.assert_not_awaited()

    async def test_query_failure_preserves_existing_calibration(self):
        with patch.object(self.module,"query_history",side_effect=OSError("recorder failed")):
            with self.assertRaises(OSError):
                await self.call(replace=True,dry=False)
        self.assertEqual(self.cal.episodes,self.old)
        self.assert_no_import()

    async def test_storage_failure_does_not_reset_collector_or_refresh(self):
        self.cal.save_locked.side_effect=OSError("storage failed")
        with patch.object(self.module,"query_history",return_value=(self.new,{})):
            with self.assertRaises(OSError):
                await self.call(replace=True,dry=False)
        self.assertEqual(self.cal.episodes,self.old)
        self.observer.collector.reset.assert_not_called()
        self.observer.async_request_refresh.assert_not_awaited()

    async def test_bounds_and_flags_validated_before_query(self):
        for days in (0,15,True,1.5):
            with self.assertRaises(ValueError):
                await self.module.import_history(self.hass,self.observer,days,dry_run=True)
        with self.assertRaises(ValueError):
            await self.module.import_history(self.hass,self.observer,3,dry_run="false")
        self.recorder.async_add_executor_job.assert_not_awaited()
        self.assert_no_import()
