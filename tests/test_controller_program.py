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
from custom_components.hottub_manager.observation_cycle import ProgramSnapshot

class Transport:
    def __init__(self):
        self.target=36
        self.sent=[]
        self.water=37.0
        self.heating=False
        self.thermal_supported=True
        self.thermal_requirements=[]
        self.native_requirements=[]
    async def read(self):
        return Reading(self.target,26.5,40,.5,True,True,True,"Off","Off","ready",
                       self.water,self.heating,self.thermal_supported)
    async def set_temperature(self,target,*,expected_before=None,require_thermal=False,require_native=False):
        if expected_before!=self.target:
            raise AssertionError("Expected physical baseline")
        self.thermal_requirements.append(require_thermal)
        self.native_requirements.append(require_native)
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
                                       program_current=lambda p:p==self.program,
                                       automatic_current=lambda actor,source:actor=="admin" and source=="climate.spa")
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
    async def test_missing_invalid_or_failed_final_authority_cannot_arm(self):
        for guard in (None,lambda a,s:False,lambda a,s:1,lambda a,s:1/0):
            with self.subTest(guard=guard):
                self.setUp()
                await self.supervised()
                self.runtime.automatic_current=guard
                self.assertFalse(await self.runtime.arm_automatic("admin"))
                self.assertEqual(self.transport.sent,[35.5])

    async def test_stale_epoch_cannot_run_or_revoke_new_arm(self):
        await self.armed()
        old=self.runtime.automatic_epoch
        await self.supervised_again()
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertIsNot(self.runtime.automatic_epoch,old)
        self.assertFalse(self.runtime.revoke_automatic_epoch(old))
        self.assertEqual((await self.runtime.run_automatic(expected_epoch=old)).status,"automatic_disarmed")
        self.assertEqual((await self.runtime.run_automatic(expected_epoch=self.runtime.automatic_epoch)).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,35,38.5])

    async def supervised_again(self):
        await self.runtime.cancel()
        permit=await self.runtime.prepare("admin",35)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")
        self.program=replace(self.program,before=35)

    async def test_independent_authority_loss_during_final_transport_guard(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        await self.armed()
        async def reject(*args,**kwargs):
            self.runtime.automatic_current=lambda actor,source:False
            self.assertFalse(self.runtime.transmission_current())
            raise PreTransmissionRejected("Authority withdrawn")
        self.transport.set_temperature=reject
        self.assertEqual((await self.runtime.run_automatic()).status,"pre_transmission_rejected")
        self.assertEqual(self.transport.sent,[35.5])
        self.assertEqual(self.journal.completed,["acknowledged","not_sent"])
        self.assertIsNone(self.runtime.automatic_epoch)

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

    def observing(self,status="refreshing",*,generation=1,started=100,deadline=115):
        self.snapshot=ProgramSnapshot(status,"climate.spa",generation,
            program=self.program if status=="ready" else None,started=started,deadline=deadline)
        self.runtime.program_status=lambda:self.snapshot

    async def test_bounded_refresh_preserves_permission_without_using_old_program(self):
        await self.armed()
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        old=self.program
        self.program=None
        self.observing()
        for now in (100,110,114.9):
            self.clock=now
            self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
            self.assertEqual(self.runtime.automatic_baseline,38.5)
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.program=replace(old,observed=self.clock,before=38.5,target=28,reason="standby")
        self.observing("ready")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertEqual(self.runtime.demand_status()["state"],"standby")
        self.assertFalse(self.runtime.demand_status()["review_required"])

    async def test_successive_refreshes_cannot_extend_deferral_deadline(self):
        await self.armed()
        self.program=None
        self.observing()
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.clock=110
        self.observing(generation=2,started=110,deadline=125)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.clock=115
        self.assertEqual((await self.runtime.run_automatic()).status,"program_unavailable")
        self.assertEqual(self.runtime.demand_status()["state"],"review_required")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],35.5)
        self.assertIsNone(self.runtime.automatic_baseline)
        self.assertEqual(self.transport.sent,[35.5])

    async def test_failed_or_malformed_refresh_never_preserves_automatic_permission(self):
        for status in ("failed","source_unavailable","configuration_changed","refresh_timed_out"):
            with self.subTest(status=status):
                self.setUp()
                await self.armed()
                self.program=None
                self.observing(status)
                self.assertEqual((await self.runtime.run_automatic()).status,"program_unavailable")
                self.assertIsNone(self.runtime.automatic_baseline)
                self.assertTrue(self.runtime.demand_status()["review_required"])

    async def test_completed_new_generation_cannot_revive_an_expired_defer_window(self):
        await self.armed()
        old=self.program
        self.program=None
        self.observing()
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.clock=110
        self.observing(generation=2,started=110,deadline=125)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.clock=120
        self.program=replace(old,observed=120)
        self.observing("ready",generation=2,started=110,deadline=125)
        self.assertEqual((await self.runtime.run_automatic()).status,"program_unavailable")
        self.assertIsNone(self.runtime.automatic_baseline)
        self.assertEqual(self.transport.sent,[35.5])

    async def test_physical_pretransmission_failure_is_never_mislabelled_as_refresh(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        for status in ("ready","refreshing"):
            with self.subTest(status=status):
                self.setUp()
                await self.armed()
                self.observing("ready")
                async def physical_rejected(*args,**kwargs):
                    # The transport rejects a physical condition before the
                    # observer guard has been called. A concurrent refresh is
                    # not evidence that it caused the rejection.
                    if status=="refreshing":
                        self.program=None
                        self.observing()
                    raise PreTransmissionRejected("Native Ready mode not confirmed")
                self.transport.set_temperature=physical_rejected
                self.assertEqual((await self.runtime.run_automatic()).status,"pre_transmission_rejected")
                self.assertIsNone(self.runtime.automatic_baseline)
                self.assertEqual(self.transport.sent,[35.5])

    async def test_refresh_during_durable_intent_defers_only_the_unsent_command(self):
        await self.armed()
        old=self.program
        async def refresh_started():
            self.program=None
            self.observing()
        self.journal.after_begin=refresh_started
        result=await self.runtime.run_automatic()
        self.assertEqual(result.status,"awaiting_observation")
        self.assertEqual(self.journal.completed,["acknowledged","not_sent"])
        self.assertEqual(self.runtime.automatic_baseline,35.5)
        self.assertEqual(self.transport.sent,[35.5])
        self.journal.after_begin=None
        self.program=replace(old,observed=101,target=28,reason="standby")
        self.clock=101
        self.observing("ready")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,28])

    async def test_completed_replacement_plan_can_follow_an_unsent_old_command(self):
        await self.armed()
        async def completed_refresh():
            self.program=replace(self.program,target=28,reason="standby")
            self.observing("ready")
        self.journal.after_begin=completed_refresh
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.assertEqual(self.transport.sent,[35.5])
        self.assertEqual(self.runtime.automatic_baseline,35.5)
        self.journal.after_begin=None
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,28])

    async def test_revoked_gate_or_manual_change_during_refresh_cannot_defer_unsent_command(self):
        for reason in ("gate","manual","cancel"):
            with self.subTest(reason=reason):
                self.setUp()
                await self.armed()
                async def changed():
                    self.program=None
                    self.observing()
                    if reason=="gate": self.gate_clear=False
                    elif reason=="manual": self.transport.target=37
                    else: self.runtime.revoke()
                self.journal.after_begin=changed
                self.assertEqual((await self.runtime.run_automatic()).status,"authorization_changed")
                self.assertIsNone(self.runtime.automatic_baseline)
                self.assertEqual(self.transport.sent,[35.5])

    async def test_supervised_acknowledgement_alone_is_not_an_automatic_demand_claim(self):
        await self.supervised()
        self.assertEqual(self.runtime.demand_status()["state"],"none")
        self.assertIsNone(self.runtime.demand_status()["last_acknowledged_target"])
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.runtime.demand_status()["state"],"owned")

    async def test_revocation_retains_acknowledged_target_for_review_without_replay(self):
        await self.armed()
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        await self.runtime.cancel()
        status=self.runtime.demand_status()
        self.assertEqual(status["state"],"review_required")
        self.assertEqual(status["last_acknowledged_target"],38.5)
        self.assertFalse(status["cleanup_authorized"])
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_acknowledgement_after_cancellation_still_records_the_actual_command(self):
        await self.armed()
        async def acknowledged_after_revoke(operation,target):
            self.runtime.revoke()
            return await self.transport.read()
        self.transport.wait_readback=acknowledged_after_revoke
        result=await self.runtime.run_automatic()
        self.assertEqual(result.status,"acknowledged")
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["last_acknowledged_target"]),("review_required",38.5))
        self.assertEqual(status["operation"],result.operation)
        self.assertIsNone(self.runtime.automatic_baseline)
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_external_target_is_distinct_from_last_acknowledged_command(self):
        await self.armed()
        self.transport.target=37
        self.assertEqual((await self.runtime.run_automatic()).status,"external_target_changed")
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["last_acknowledged_target"],status["external_target"]),
                         ("external_override",35.5,37))
        self.assertFalse(status["cleanup_authorized"])

    async def test_uncertain_command_does_not_promote_requested_target_to_acknowledged(self):
        await self.armed()
        self.transport.wait_readback=AsyncMock(side_effect=TimeoutError())
        self.assertEqual((await self.runtime.run_automatic()).status,"write_uncertain")
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["last_acknowledged_target"]),("uncertain",35.5))
        self.assertTrue(status["review_required"])
        self.assertEqual(self.journal.record["target"],38.5)

    async def test_task_cancellation_during_readback_reports_uncertainty(self):
        await self.armed()
        self.transport.wait_readback=AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime.run_automatic()
        self.assertEqual(self.runtime.demand_status()["state"],"uncertain")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],35.5)
        self.assertTrue(self.runtime.supervised.actuator.faulted)
        self.assertEqual(self.journal.record["target"],38.5)
        self.assertIsNone(self.runtime.automatic_baseline)

    async def test_failed_rearming_does_not_leave_demand_labelled_as_owned(self):
        await self.armed()
        self.assertEqual(self.runtime.demand_status()["state"],"owned")
        self.program=None
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertIsNone(self.runtime.automatic_baseline)
        self.assertEqual(self.runtime.demand_status()["state"],"review_required")
        self.assertFalse(self.runtime.demand_status()["cleanup_authorized"])

    async def test_native_strategy_can_arm_and_send_without_numeric_water(self):
        self.runtime.strategy="native"
        self.program=replace(self.program,strategy="native")
        self.transport.water=None
        await self.armed()
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertEqual(self.transport.native_requirements,[False,True])
        self.assertEqual(self.transport.thermal_requirements,[False,False])

    async def test_native_requires_known_heater_and_matching_strategy(self):
        await self.supervised()
        self.runtime.strategy="native"
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.program=replace(self.program,strategy="native")
        self.transport.heating=None
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[35.5])
