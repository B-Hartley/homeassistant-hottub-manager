"""Actual runtime, shared actuator and commissioning gate; simulated spa."""
import asyncio
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from custom_components.hottub_manager.actuator import Reading
from custom_components.hottub_manager.controller_runtime import ControllerRuntime
from custom_components.hottub_manager.commissioning_gate import CommissioningGate,Evidence as GateEvidence
from custom_components.hottub_manager.supervised_test import Evidence
from custom_components.hottub_manager.target_program import TargetProgram

class Transport:
    def __init__(self):
        self.target=36
        self.sent=[]
        self.water=37.0
        self.heating=False
        self.thermal_supported=True
        self.thermal_requirements=[]
    async def read(self):
        return Reading(self.target,26.5,40,.5,True,True,True,"Off","Off","ready",
                       self.water,self.heating,self.thermal_supported)
    async def set_temperature(self,target,*,expected_before=None,require_thermal=False):
        if expected_before!=self.target:
            raise AssertionError("Expected physical baseline")
        self.thermal_requirements.append(require_thermal)
        self.sent.append(target)
        self.target=target
    async def wait_readback(self,operation,target):
        return await self.read()

class Journal:
    def __init__(self):
        self.record=None
        self.completed=[]
        self.after_begin=None
    async def pending(self):
        return self.record is not None
    async def pending_record(self):
        return self.record
    async def begin(self,operation,target):
        self.record={"operation":operation,"target":target}
        if self.after_begin is not None:
            await self.after_begin()
    async def complete(self,operation,outcome):
        assert self.record["operation"]==operation
        self.completed.append(outcome)
        self.record=None

class RuntimeProgramTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock=100
        self.transport=Transport()
        self.journal=Journal()
        self.store=SimpleNamespace(async_save=AsyncMock())
        self.gate_clear=True
        async def gate_evidence(actor):
            return GateEvidence(actor=="admin",self.gate_clear,True,True,True,"climate.spa")
        self.gate=CommissioningGate(self.store,"climate.spa",lambda:self.clock,gate_evidence)
        self.program=TargetProgram("climate.spa",100,35.5,38.5,"planned_preheat",1,2,"a")
        async def read_program():
            return self.program
        async def evidence(actor):
            return Evidence(actor=="admin",True,True,True,True,True)
        self.runtime=ControllerRuntime(self.transport,self.journal,self.gate,evidence,
                                       lambda:self.clock,program_reader=read_program,
                                       program_current=lambda p:p==self.program)
    async def supervised(self):
        permit=await self.runtime.prepare("admin",35.5)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")
    async def armed(self):
        await self.supervised()
        self.assertTrue(await self.runtime.arm_automatic("admin"))
    async def test_never_arm_without_actual_supervised_acknowledgement(self):
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        await self.supervised()
        self.assertFalse(await self.runtime.arm_automatic("other"))
        self.gate_clear=False
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[35.5])
    async def test_full_target_immediately_and_wait_for_new_observation(self):
        await self.armed()
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.program=replace(self.program,before=38.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.program=replace(self.program,target=28,reason="grid_constraint")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertEqual(self.journal.completed,["acknowledged"]*3)
        self.assertEqual(self.transport.thermal_requirements,[False,True,False])
    async def test_missing_water_prevents_arming_after_supervised_test(self):
        await self.supervised()
        self.transport.water=None
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[35.5])
    async def test_thermal_evidence_lost_after_arm_revokes_automatic_permission(self):
        await self.armed()
        self.transport.heating=None
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_source_unverified")
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5])
    async def test_thermal_evidence_lost_after_durable_intent_is_not_sent(self):
        await self.armed()
        async def changed():
            self.transport.water=None
        self.journal.after_begin=changed
        self.assertEqual((await self.runtime.run_automatic()).status,"physical_thermal_unverified")
        self.assertEqual(self.journal.completed,["acknowledged","not_sent"])
        self.assertEqual(self.transport.sent,[35.5])
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")

    async def test_owned_standby_removes_demand_without_numeric_thermal_fields(self):
        await self.armed()
        self.program=replace(self.program,target=28,reason="grid_constraint")
        self.transport.water=None
        self.transport.heating=None
        self.transport.thermal_supported=False
        result=await self.runtime.run_automatic()
        self.assertEqual(result.status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,28])
        self.assertEqual(self.transport.thermal_requirements,[False,False])

    async def test_owned_standby_still_executes_if_water_is_lost_during_journal_save(self):
        await self.armed()
        self.program=replace(self.program,target=28,reason="manual_finish_or_pause")
        async def changed():
            self.transport.water=None
            self.transport.heating=None
        self.journal.after_begin=changed
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,28])
        self.assertEqual(self.journal.completed,["acknowledged","acknowledged"])

    async def test_unavailable_program_revokes_and_cannot_resume_automatically(self):
        await self.armed()
        original=self.program
        self.program=None
        self.assertEqual((await self.runtime.run_automatic()).status,"program_unavailable")
        self.program=original
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[35.5])

    async def test_missing_or_failed_final_program_validator_blocks_arming(self):
        await self.supervised()
        self.runtime.program_current=None
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.runtime.program_current=lambda p:1
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        def failed(_):
            raise RuntimeError("observer unavailable")
        self.runtime.program_current=failed
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[35.5])
    async def test_revision_change_during_durable_intent_save(self):
        await self.armed()
        async def changed():
            self.program=replace(self.program,session_revision=3)
        self.journal.after_begin=changed
        self.assertEqual((await self.runtime.run_automatic()).status,"authorization_changed")
        self.assertEqual(self.journal.completed,["acknowledged","not_sent"])
        self.assertEqual(self.transport.sent,[35.5])
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
    async def test_external_change_relinquishes_ownership_even_if_target_matches_plan(self):
        await self.armed()
        self.transport.target=38.5
        self.program=replace(self.program,before=38.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"external_target_changed")
        self.assertEqual(self.transport.sent,[35.5])
        self.assertFalse(await self.runtime.arm_automatic("admin"))
    async def test_stale_program_and_changed_identity_do_not_send(self):
        await self.armed()
        self.clock=146
        self.assertEqual((await self.runtime.run_automatic()).status,"program_unavailable")
        self.program=replace(self.program,observed=146,source="climate.other")
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5])
    async def test_uncertain_write_blocks_supervised_and_automatic_retries(self):
        await self.armed()
        async def no_ack(operation,target):
            raise TimeoutError()
        self.transport.wait_readback=no_ack
        self.assertEqual((await self.runtime.run_automatic()).status,"write_uncertain")
        self.assertTrue(await self.journal.pending())
        self.assertTrue(self.runtime.supervised.actuator.faulted)
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        with self.assertRaises(ValueError):
            await self.runtime.prepare("admin",38)
        self.assertEqual(self.transport.sent,[35.5,38.5])
    async def test_cancel_during_automatic_authorization_does_not_send(self):
        await self.armed()
        entered=asyncio.Event()
        release=asyncio.Event()
        async def after_begin():
            entered.set()
            await release.wait()
        self.journal.after_begin=after_begin
        run=asyncio.create_task(self.runtime.run_automatic())
        await entered.wait()
        cancel=asyncio.create_task(self.runtime.cancel())
        await asyncio.sleep(0)
        release.set()
        self.assertEqual((await run).status,"authorization_changed")
        await cancel
        self.assertEqual(self.transport.sent,[35.5])
        self.assertFalse(await self.runtime.arm_automatic("admin"))
    async def test_restart_never_reuses_supervised_proof_or_gate(self):
        await self.armed()
        await self.runtime.close()
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"controller_closed")
        async def evidence(actor): return Evidence(True,True,True,True,True,True)
        async def program(): return self.program
        fresh=ControllerRuntime(self.transport,self.journal,self.gate,evidence,
                                lambda:self.clock,program_reader=program,
                                program_current=lambda p:p==self.program)
        self.assertFalse(await fresh.arm_automatic("admin"))
        self.assertEqual((await fresh.run_automatic()).status,"automatic_disarmed")
