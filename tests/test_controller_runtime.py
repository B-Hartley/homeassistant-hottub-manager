import asyncio
import unittest
from custom_components.hottub_manager.controller_runtime import ControllerRuntime
from custom_components.hottub_manager.supervised_test import Evidence
from custom_components.hottub_manager.actuator import Reading

class Transport:
    def __init__(self):
        self.target=36
        self.sent=[]
    async def read(self):
        return Reading(self.target,26.5,40,.5,True,True,True,native_mode="ready")
    async def set_temperature(self,target,*,expected_before=None):
        self.sent.append(target)
        self.target=target
    async def wait_readback(self,operation,target):
        return await self.read()

class Journal:
    def __init__(self):
        self.record=None
    async def pending(self):
        return self.record is not None
    async def pending_record(self):
        return self.record
    async def begin(self,operation,target):
        self.record={"operation":operation,"target":target}
    async def complete(self,operation,outcome):
        self.record=None

class Gate:
    def __init__(self):
        self.armed=True
    def disarm(self):
        self.armed=False

class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.transport=Transport()
        self.journal=Journal()
        self.gate=Gate()
        async def evidence(actor):
            return Evidence(actor=="admin",True,True,True,True,True)
        self.runtime=ControllerRuntime(self.transport,self.journal,self.gate,evidence,lambda:0)

    async def test_single_use_and_disarm(self):
        permit=await self.runtime.prepare("admin",35.5)
        self.assertFalse(self.gate.armed)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[35.5])

    async def test_close_invalidates_permit(self):
        permit=await self.runtime.prepare("admin",35.5)
        await self.runtime.close()
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"controller_closed")
        with self.assertRaises(RuntimeError):
            await self.runtime.prepare("admin",35.5)
        self.assertFalse(self.gate.armed)
        self.assertEqual(self.transport.sent,[])

    async def test_recovery_invalidates_permit(self):
        permit=await self.runtime.prepare("admin",35.5)
        self.assertEqual((await self.runtime.inspect_recovery()).status,"no_pending_operation")
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[])

    async def test_close_during_authorization_prevents_write(self):
        permit=await self.runtime.prepare("admin",35.5)
        entered=asyncio.Event()
        release=asyncio.Event()
        async def evidence(actor):
            entered.set()
            await release.wait()
            return Evidence(True,True,True,True,True,True)
        self.runtime.evidence=evidence
        execute=asyncio.create_task(self.runtime.execute("admin",permit.token))
        await entered.wait()
        close=asyncio.create_task(self.runtime.close())
        await asyncio.sleep(0)
        self.assertTrue(self.runtime.closed)
        self.assertFalse(close.done())
        release.set()
        self.assertEqual((await execute).status,"authorization_changed")
        await close
        self.assertEqual(self.transport.sent,[])

    async def test_close_drains_already_sent_command(self):
        permit=await self.runtime.prepare("admin",35.5)
        entered=asyncio.Event()
        release=asyncio.Event()
        async def readback(operation,target):
            entered.set()
            await release.wait()
            return await self.transport.read()
        self.transport.wait_readback=readback
        execute=asyncio.create_task(self.runtime.execute("admin",permit.token))
        await entered.wait()
        close=asyncio.create_task(self.runtime.close())
        await asyncio.sleep(0)
        self.assertFalse(close.done())
        self.assertTrue(await self.journal.pending())
        release.set()
        self.assertEqual((await execute).status,"acknowledged")
        await close
        self.assertFalse(await self.journal.pending())
        self.assertEqual(self.transport.sent,[35.5])

    async def test_cancel_revokes_permit_without_writing(self):
        permit=await self.runtime.prepare("admin",35.5)
        await self.runtime.cancel()
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"invalid_permit")
        self.assertFalse(self.gate.armed)
        self.assertEqual(self.transport.sent,[])

    async def test_cancel_during_authorization_revokes_unsent_command(self):
        permit=await self.runtime.prepare("admin",35.5)
        entered=asyncio.Event()
        release=asyncio.Event()
        async def evidence(actor):
            entered.set()
            await release.wait()
            return Evidence(True,True,True,True,True,True)
        self.runtime.evidence=evidence
        execute=asyncio.create_task(self.runtime.execute("admin",permit.token))
        await entered.wait()
        cancel=asyncio.create_task(self.runtime.cancel())
        await asyncio.sleep(0)
        self.assertFalse(cancel.done())
        release.set()
        self.assertEqual((await execute).status,"authorization_changed")
        await cancel
        self.assertEqual(self.transport.sent,[])

    async def test_review_is_read_only_and_rechecks_identity_after_readback(self):
        from unittest.mock import AsyncMock

        self.journal.record = {"operation": "pending", "target": 36}
        self.journal.resolve_reviewed = AsyncMock(return_value="reviewed")
        result = await self.runtime.inspect_recovery()
        self.assertEqual(result.status, "recovery_target_matches")
        for expected, approvals, status in (
            (36, [False], "recovery_unauthorized"),
            (37, [True], "recovery_target_changed"),
            (36, [True, False], "recovery_unauthorized"),
        ):
            with self.subTest(expected=expected, approvals=approvals):
                result = await self.runtime.review_recovery(
                    "pending", expected, "admin", AsyncMock(side_effect=approvals)
                )
                self.assertEqual(result.status, status)
                self.journal.resolve_reviewed.assert_not_awaited()
        result = await self.runtime.review_recovery(
            "pending", 36, "admin", AsyncMock(return_value=True)
        )
        self.assertEqual(result.status, "reviewed")
        self.journal.resolve_reviewed.assert_awaited_once_with("pending", 36, "admin")
        self.assertFalse(self.transport.sent)

    async def test_close_prevents_recovery_inspection_or_approval(self):
        from unittest.mock import AsyncMock

        await self.runtime.close()
        approve = AsyncMock(return_value=True)
        self.assertEqual((await self.runtime.inspect_recovery()).status, "controller_closed")
        result = await self.runtime.review_recovery("pending", 36, "admin", approve)
        self.assertEqual(result.status, "controller_closed")
        approve.assert_not_awaited()
        self.assertFalse(self.transport.sent)
