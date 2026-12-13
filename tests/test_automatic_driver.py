"""Scheduler acceptance through the real runtime, actuator and test transport."""
import asyncio
import unittest
from dataclasses import replace

import test_controller_program as fixtures
import test_demand_release as release_fixtures
from custom_components.hottub_manager.automatic_driver import AutomaticDriver


class DriverTests(unittest.IsolatedAsyncioTestCase):
    async def setup_armed(self):
        self.fixture=fixtures.RuntimeProgramTests()
        self.fixture.setUp()
        await self.fixture.armed()
        self.runtime=self.fixture.runtime
        self.epoch=self.runtime.automatic_epoch
        self.driver=AutomaticDriver(self.runtime,poll_seconds=.01)
        return self.fixture

    async def test_unarmed_driver_never_arms_or_writes(self):
        f=fixtures.RuntimeProgramTests()
        f.setUp()
        driver=AutomaticDriver(f.runtime)
        self.assertEqual((await driver.run(None)).status,"automatic_disarmed")
        self.assertEqual(f.transport.sent,[])

    async def test_second_driver_cannot_run_and_stop_revokes_before_intent_send(self):
        f=await self.setup_armed()
        entered,resume=asyncio.Event(),asyncio.Event()
        async def save():
            entered.set()
            await resume.wait()
        f.journal.after_begin=save
        task=asyncio.create_task(self.driver.run(self.epoch))
        await asyncio.wait_for(entered.wait(),1)
        self.assertTrue(self.driver.running)
        second=AutomaticDriver(self.runtime)
        self.assertEqual((await second.run(self.epoch)).status,"driver_already_running")
        self.assertEqual((await self.driver.run(self.epoch)).status,"driver_already_running")
        self.driver.stop()
        self.assertIsNone(self.runtime.automatic_epoch)
        resume.set()
        self.assertEqual((await asyncio.wait_for(task,1)).status,"authorization_changed")
        self.assertEqual(f.transport.sent,[35.5])
        self.assertEqual(f.journal.completed,["acknowledged","not_sent"])
        self.assertFalse(self.driver.running)
        self.assertIsNone(self.runtime._driver_epoch)

    async def test_stop_drains_sent_command_without_automatic_retry(self):
        f=await self.setup_armed()
        entered,resume=asyncio.Event(),asyncio.Event()
        async def ack(operation,target):
            entered.set()
            await resume.wait()
            return await f.transport.read()
        f.transport.wait_readback=ack
        task=asyncio.create_task(self.driver.run(self.epoch))
        await asyncio.wait_for(entered.wait(),1)
        self.driver.stop()
        self.assertFalse(task.done())
        resume.set()
        self.assertEqual((await asyncio.wait_for(task,1)).status,"driver_stopped")
        self.assertEqual(f.transport.sent,[35.5,38.5])
        self.assertEqual(self.runtime.demand_status()["state"],"review_required")
        self.assertFalse(await f.journal.pending())

    async def test_timeout_after_transmission_preserves_pending_journal(self):
        f=await self.setup_armed()
        async def ack(operation,target):
            await asyncio.Event().wait()
        f.transport.wait_readback=ack
        driver=AutomaticDriver(self.runtime,poll_seconds=.01,cycle_timeout=.1)
        result=await asyncio.wait_for(driver.run(self.epoch),2)
        self.assertEqual(result.status,"driver_cycle_timeout")
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual(f.transport.sent,[35.5,38.5])
        self.assertEqual(self.runtime.demand_status()["state"],"uncertain")
        self.assertTrue(await f.journal.pending())

    async def test_poll_applies_new_observation_then_stops_on_external_change(self):
        f=await self.setup_armed()
        original=f.transport.set_temperature
        standby=asyncio.Event()
        async def send(target,**kwargs):
            await original(target,**kwargs)
            if target==38.5:
                f.program=replace(f.program,before=38.5,target=28,reason="standby")
            elif target==28:
                standby.set()
        f.transport.set_temperature=send
        task=asyncio.create_task(self.driver.run(self.epoch))
        await asyncio.wait_for(standby.wait(),1)
        # Allow the acknowledged standby to become the runtime's baseline.
        for _ in range(100):
            if self.runtime.automatic_baseline==28:
                break
            await asyncio.sleep(.001)
        self.assertEqual(self.runtime.automatic_baseline,28)
        f.transport.target=37
        result=await asyncio.wait_for(task,1)
        self.assertEqual(result.status,"external_target_changed")
        self.assertEqual(f.transport.sent,[35.5,38.5,28])
        self.assertIsNone(self.runtime.automatic_epoch)

    async def test_stop_while_owned_demand_release_is_checking(self):
        f=release_fixtures.DemandReleaseTests()
        f.setUp()
        await f.armed()
        f.program=None
        entered,resume=asyncio.Event(),asyncio.Event()
        async def evidence(actor):
            entered.set()
            await resume.wait()
            return f.release_clear
        f.runtime.release_evidence=evidence
        driver=AutomaticDriver(f.runtime)
        task=asyncio.create_task(driver.run(f.runtime.automatic_epoch))
        await asyncio.wait_for(entered.wait(),1)
        driver.stop()
        resume.set()
        self.assertEqual((await asyncio.wait_for(task,1)).status,"demand_release_withheld")
        self.assertEqual(f.transport.sent,[35.5,38.5])
        self.assertEqual(f.runtime.demand_status()["state"],"review_required")

    async def test_cancel_driver_task_during_intent_save_fails_closed(self):
        f=await self.setup_armed()
        entered=asyncio.Event()
        async def save():
            entered.set()
            await asyncio.Event().wait()
        f.journal.after_begin=save
        task=asyncio.create_task(self.driver.run(self.epoch))
        await asyncio.wait_for(entered.wait(),1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertFalse(self.driver.running)
        self.assertTrue(await f.journal.pending())
        self.assertEqual(f.transport.sent,[35.5])

    async def test_rejected_timing(self):
        f=fixtures.RuntimeProgramTests()
        f.setUp()
        for value in (0,6,float("nan"),float("inf"),True):
            with self.subTest(value=value),self.assertRaises(ValueError):
                AutomaticDriver(f.runtime,poll_seconds=value)
