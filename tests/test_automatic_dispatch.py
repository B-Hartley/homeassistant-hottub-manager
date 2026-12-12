import asyncio
import unittest
from types import SimpleNamespace
from custom_components.hottub_manager.automatic_dispatch import AutomaticDispatch

class Runtime:
    def __init__(self):
        self.ticket=None
        self.calls=[]
        self.entered=asyncio.Event()
        self.release=asyncio.Event()
        self.release.set()

    def dispatch_ticket(self):
        return self.ticket

    def revoke(self):
        self.ticket=None

    async def run_automatic(self,*,expected_ticket):
        self.calls.append(expected_ticket)
        self.entered.set()
        await self.release.wait()
        return SimpleNamespace(status="acknowledged")

class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runtime=Runtime()
        self.dispatch=AutomaticDispatch()
        self.addAsyncCleanup(self.dispatch.close)

    async def test_no_arm_no_task(self):
        self.dispatch.notify(self.runtime,1)
        self.assertIsNone(self.dispatch.task)
        self.assertEqual(self.runtime.calls,[])

    async def test_duplicate_and_out_of_order_notifications_do_not_execute(self):
        self.runtime.ticket=(1,("admin",1))
        self.dispatch.notify(self.runtime,2)
        self.dispatch.notify(self.runtime,2)
        self.dispatch.notify(self.runtime,1)
        await self.dispatch.task
        self.dispatch.notify(self.runtime,1)
        self.assertIsNone(self.dispatch.task)
        self.assertEqual(len(self.runtime.calls),1)

    async def test_coalesce_latest_while_one_command_is_running(self):
        self.runtime.ticket=(1,("admin",1))
        self.runtime.release.clear()
        self.dispatch.notify(self.runtime,1)
        await self.runtime.entered.wait()
        for generation in (2,3,4,3):
            self.dispatch.notify(self.runtime,generation)
        self.assertEqual(self.dispatch.pending[-1],4)
        self.assertEqual(len(self.runtime.calls),1)
        task=self.dispatch.task
        self.runtime.release.set()
        await task
        self.assertEqual(len(self.runtime.calls),2)
        self.assertEqual(self.dispatch.status(),{"pending":False,"running":False,
                                                  "last_result":"acknowledged"})

    async def test_revocation_and_rearm_cannot_inherit_queued_work(self):
        self.runtime.ticket=(1,("admin",1))
        self.dispatch.notify(self.runtime,1)
        self.runtime.ticket=(1,("admin",2))
        await self.dispatch.task
        self.assertEqual(self.runtime.calls,[])
        self.assertEqual(self.dispatch.last_status,"automatic_request_superseded")
        self.dispatch.notify(self.runtime,2)
        await self.dispatch.task
        self.assertEqual(self.runtime.calls,[(1,("admin",2))])

    async def test_shutdown_drops_pending_and_drains_active_readback(self):
        self.runtime.ticket=(1,("admin",1))
        self.runtime.release.clear()
        self.dispatch.notify(self.runtime,1)
        await self.runtime.entered.wait()
        self.dispatch.notify(self.runtime,2)
        self.runtime.revoke()
        close=asyncio.create_task(self.dispatch.close())
        await asyncio.sleep(0)
        self.assertFalse(close.done())
        self.assertIsNone(self.dispatch.pending)
        self.dispatch.notify(self.runtime,3)
        self.runtime.release.set()
        await close
        self.assertEqual(len(self.runtime.calls),1)
        self.assertIsNone(self.dispatch.task)

    async def test_task_creation_failure_revokes_and_closes_coroutine(self):
        def fail(_):
            raise RuntimeError("no task")
        self.dispatch.start_task=fail
        self.runtime.ticket=(1,("admin",1))
        self.dispatch.notify(self.runtime,1)
        self.assertIsNone(self.runtime.ticket)
        self.assertIsNone(self.dispatch.task)
        self.assertIsNone(self.dispatch.pending)
        self.assertEqual(self.dispatch.last_status,"dispatch_error")
