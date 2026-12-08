import asyncio
import unittest
from dataclasses import replace
from custom_components.hottub_manager.actuator import Actuator,Reading
from custom_components.hottub_manager.policy import Decision

class Transport:
    def __init__(self):
        self.reading=Reading(28,26.5,40,.5,True,True,True)
        self.writes=[]
        self.ack=True
    async def read(self): return self.reading
    async def set_temperature(self,target):
        self.writes.append(target)
        if self.ack: self.reading=replace(self.reading,target=target)
    async def wait_readback(self,op,target): return self.reading

class Journal:
    def __init__(self): self.record=None
    async def pending(self): return self.record is not None
    async def begin(self,op,target): self.record=(op,target)
    async def complete(self,op,outcome): self.record=None

async def yes(decision): return True
async def no(decision): return False

class ActuatorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.t=Transport()
        self.j=Journal()
        self.a=Actuator(self.t,self.j,yes)
        self.d=Decision(38.5,"session",True)
    async def test_observe(self):
        self.assertEqual((await self.a.apply(replace(self.d,may_write=False))).status,"observation_or_inhibited")
        self.assertEqual(self.t.writes,[])
    async def test_ack(self):
        self.assertEqual((await self.a.apply(self.d)).status,"acknowledged")
        self.assertFalse(await self.j.pending())
    async def test_idempotence(self):
        await asyncio.gather(self.a.apply(self.d),self.a.apply(self.d))
        self.assertEqual(self.t.writes,[38.5])
    async def test_cap(self):
        self.assertEqual((await self.a.apply(replace(self.d,target=41))).status,"invalid_or_unavailable")
    async def test_step(self):
        self.assertEqual((await self.a.apply(replace(self.d,target=38.2))).status,"invalid_or_unavailable")
    async def test_stale(self):
        self.t.reading=replace(self.t.reading,fresh=False)
        self.assertEqual((await self.a.apply(self.d)).status,"invalid_or_unavailable")
    async def test_uncertain_latch(self):
        self.t.ack=False
        self.assertEqual((await self.a.apply(self.d)).status,"unacknowledged")
        self.assertTrue(await self.j.pending())
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[38.5])
    async def test_restart_pending(self):
        await self.j.begin("old",38)
        self.assertEqual((await self.a.apply(self.d)).status,"unresolved_operation")
        self.assertEqual(self.t.writes,[])
    async def test_permission(self):
        self.a.authorize=no
        self.assertEqual((await self.a.apply(self.d)).status,"authorization_changed")
        self.assertEqual(self.t.writes,[])
    async def test_recheck(self):
        calls=[]
        async def auth(d):
            calls.append(d)
            return len(calls)==1
        self.a.authorize=auth
        self.assertEqual((await self.a.apply(self.d)).status,"authorization_changed")
        self.assertFalse(await self.j.pending())
        self.assertEqual(self.t.writes,[])

    async def test_journal_read_failure_latches_without_write(self):
        async def broken():
            raise OSError("storage unavailable")
        self.j.pending=broken
        self.assertEqual((await self.a.apply(self.d)).status,"journal_unavailable")
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[])

    async def test_ambiguous_intent_save_latches_without_write(self):
        async def broken(op,target):
            self.j.record=(op,target)
            raise OSError("uncertain save")
        self.j.begin=broken
        self.assertEqual((await self.a.apply(self.d)).status,"journal_uncertain")
        self.assertTrue(await self.j.pending())
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[])

    async def test_competing_change_before_send_is_not_overwritten(self):
        original=self.j.begin
        async def begin(op,target):
            await original(op,target)
            self.t.reading=replace(self.t.reading,target=30)
        self.j.begin=begin
        self.assertEqual((await self.a.apply(self.d)).status,"physical_target_changed")
        self.assertEqual(self.t.writes,[])
        self.assertFalse(await self.j.pending())
