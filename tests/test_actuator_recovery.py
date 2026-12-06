import asyncio
import unittest
from dataclasses import replace
from custom_components.hottub_manager.actuator import Actuator,Reading
from custom_components.hottub_manager.policy import Decision

class Transport:
    def __init__(self):
        self.r=Reading(38.5,26.5,40,.5,True,True,True)
        self.writes=[]
    async def read(self): return self.r
    async def set_temperature(self,target):
        self.writes.append(target)
        self.r=replace(self.r,target=target)
    async def wait_readback(self,op,target): return self.r

class Journal:
    def __init__(self,t): self.t=t; self.record=None; self.fail=False; self.manual=False
    async def pending(self): return self.record is not None
    async def begin(self,op,target):
        self.record=op
        if self.manual: self.t.r=replace(self.t.r,target=37)
        if self.fail: raise OSError("storage failure")
    async def complete(self,op,outcome): self.record=None

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.t=Transport()
        self.j=Journal(self.t)
        async def authorize(d): return True
        self.a=Actuator(self.t,self.j,authorize)
        self.d=Decision(38,"test",True)
    async def test_manual_change_during_journal_save(self):
        self.j.manual=True
        self.assertEqual((await self.a.apply(self.d)).status,"physical_target_changed")
        self.assertEqual(self.t.writes,[])
        self.assertIsNone(self.j.record)
    async def test_storage_failure_latches_without_write(self):
        self.j.fail=True
        self.assertEqual((await self.a.apply(self.d)).status,"journal_unavailable")
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[])
    async def test_restart_preserves_pending(self):
        self.j.fail=True
        await self.a.apply(self.d)
        other=Actuator(self.t,self.j,self.a.authorize)
        self.assertEqual((await other.apply(self.d)).status,"unresolved_operation")
        self.assertEqual(self.t.writes,[])
    async def test_cancellation_during_save_latches(self):
        async def cancelled(op,target):
            self.j.record=op
            raise asyncio.CancelledError()
        self.j.begin=cancelled
        with self.assertRaises(asyncio.CancelledError):
            await self.a.apply(self.d)
        self.assertTrue(self.a.faulted)
        self.assertEqual(self.t.writes,[])
