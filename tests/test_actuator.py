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
    async def set_temperature(self,target,*,expected_before=None):
        self.writes.append(target)
        if self.ack: self.reading=replace(self.reading,target=target)
    async def wait_readback(self,op,target): return self.reading

class Journal:
    def __init__(self): self.record=None
    async def pending(self): return self.record is not None
    async def pending_record(self):
        return None if self.record is None else dict(zip(('operation','target'),self.record))
    async def begin(self,op,target): self.record=(op,target)
    async def complete(self,op,outcome): self.record=None
    async def resolve_reviewed(self,op,observed,actor):
        assert self.record[0]==op
        outcome='reviewed_target_matches' if self.record[1]==observed else 'reviewed_target_differs'
        self.review=(op,observed,actor,outcome)
        self.record=None
        return outcome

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

    async def test_recovery_matching_target_does_not_unlock_or_resend(self):
        await self.j.begin("interrupted",38.5)
        self.t.reading=replace(self.t.reading,target=38.5)
        result=await self.a.inspect_recovery()
        self.assertEqual((result.status,result.operation),("recovery_target_matches","interrupted"))
        self.assertTrue(await self.j.pending())
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[])

    async def test_recovery_different_target_remains_uncertain(self):
        await self.j.begin("interrupted",38.5)
        result=await self.a.inspect_recovery()
        self.assertEqual(result.status,"recovery_target_differs")
        self.assertTrue(await self.j.pending())
        self.assertTrue(self.a.faulted)
        self.assertEqual(self.t.writes,[])

    async def test_recovery_stale_readback_does_not_unlock(self):
        await self.j.begin("interrupted",38.5)
        self.t.reading=replace(self.t.reading,target=38.5,fresh=False)
        self.assertEqual((await self.a.inspect_recovery()).status,"recovery_readback_unavailable")
        self.assertTrue(await self.j.pending())
        self.assertEqual(self.t.writes,[])

    async def test_recovery_missing_record_does_not_clear_existing_fault(self):
        self.a.faulted=True
        self.assertEqual((await self.a.inspect_recovery()).status,"fault_latched")
        self.assertTrue(self.a.faulted)
        self.assertEqual(self.t.writes,[])

    async def test_review_does_not_rearm_or_resend(self):
        await self.j.begin("old",38.5)
        result=await self.a.review_recovery("old",28,"admin",yes)
        self.assertEqual(result.status,"reviewed_target_differs")
        self.assertEqual(self.j.review,("old",28,"admin","reviewed_target_differs"))
        self.assertFalse(await self.j.pending())
        self.assertEqual((await self.a.apply(self.d)).status,"fault_latched")
        self.assertEqual(self.t.writes,[])

    async def test_review_rejects_stale_selection(self):
        await self.j.begin("old",38.5)
        self.assertEqual((await self.a.review_recovery("other",28,"admin",yes)).status,"recovery_operation_changed")
        self.assertEqual((await self.a.review_recovery("old",29,"admin",yes)).status,"recovery_target_changed")
        self.assertTrue(await self.j.pending())
        self.assertEqual(self.t.writes,[])

    async def test_review_permission_rechecked(self):
        await self.j.begin("old",38.5)
        calls=[]
        async def auth(actor):
            calls.append(actor)
            return len(calls)==1
        self.assertEqual((await self.a.review_recovery("old",28,"admin",auth)).status,"recovery_unauthorized")
        self.assertTrue(await self.j.pending())
        self.assertEqual(self.t.writes,[])

    async def test_review_stale_reading(self):
        await self.j.begin("old",38.5)
        self.t.reading=replace(self.t.reading,fresh=False)
        self.assertEqual((await self.a.review_recovery("old",28,"admin",yes)).status,"recovery_readback_unavailable")
        self.assertTrue(await self.j.pending())

    async def test_review_storage_failure_keeps_latch(self):
        await self.j.begin("old",38.5)
        async def broken(*args):
            raise OSError("save failed")
        self.j.resolve_reviewed=broken
        self.assertEqual((await self.a.review_recovery("old",28,"admin",yes)).status,"recovery_review_uncertain")
        self.assertTrue(self.a.faulted)
        self.assertTrue(await self.j.pending())
        self.assertEqual(self.t.writes,[])

    async def test_same_target_probe_is_explicit_and_not_a_command_acknowledgement(self):
        from unittest.mock import AsyncMock
        self.t.reading=replace(self.t.reading,native_mode="ready",thermal_supported=True,
            heating=False,pump1="Off",pump2="Off",circulation=False)
        self.t.set_temperature=AsyncMock()
        self.j.complete=AsyncMock(wraps=self.j.complete)
        d=Decision(28,"measurement_probe",True)
        self.assertEqual((await self.a.apply(Decision(28,"session",True))).status,"already_set")
        self.assertEqual((await self.a.apply(d)).status,"invalid_probe")
        self.t.set_temperature.assert_not_awaited()
        result=await self.a.apply(d,expected_before=28,require_native=True,reassert=True)
        self.assertEqual(result.status,"setpoint_unchanged")
        self.t.set_temperature.assert_awaited_once_with(28,expected_before=28,require_native=True,require_idle=True)
        self.j.complete.assert_awaited_once_with(result.operation,"unchanged_observed")

    async def test_probe_never_transmits_a_changed_target_or_while_flowing(self):
        from unittest.mock import AsyncMock
        self.t.set_temperature=AsyncMock()
        self.t.reading=replace(self.t.reading,native_mode="ready",thermal_supported=True,
            heating=False,pump1="Off",pump2="Off",circulation=False)
        for decision,before,required in ((Decision(28.5,"measurement_probe",True),28,True),
            (Decision(28,"session",True),28,True),(Decision(28,"measurement_probe",True),28,False)):
            self.assertEqual((await self.a.apply(decision,expected_before=before,
                require_native=required,reassert=True)).status,"invalid_probe")
        self.t.reading=replace(self.t.reading,circulation=True)
        self.assertEqual((await self.a.apply(Decision(28,"measurement_probe",True),expected_before=28,
            require_native=True,reassert=True)).status,"probe_conditions_changed")
        self.t.set_temperature.assert_not_awaited()

    async def test_probe_rechecks_idle_after_journalling(self):
        from unittest.mock import AsyncMock
        self.t.reading=replace(self.t.reading,native_mode="ready",thermal_supported=True,
            heating=False,pump1="Off",pump2="Off",circulation=False)
        original=self.j.begin
        async def begin(operation,target):
            await original(operation,target)
            self.t.reading=replace(self.t.reading,pump1="Low")
        self.j.begin=begin
        self.t.set_temperature=AsyncMock()
        r=await self.a.apply(Decision(28,"measurement_probe",True),expected_before=28,
            require_native=True,reassert=True)
        self.assertEqual(r.status,"probe_conditions_changed")
        self.assertFalse(await self.j.pending())
        self.t.set_temperature.assert_not_awaited()
