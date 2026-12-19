"""One-shot owned standby release through the real runtime and actuator."""
import asyncio
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

from custom_components.hottub_manager.actuator import PreTransmissionRejected
from custom_components.hottub_manager.commissioning_gate import CommissioningGate,Evidence as GateEvidence
from custom_components.hottub_manager.controller_runtime import ControllerRuntime
from custom_components.hottub_manager.demand_release import ReleaseEvidence
from custom_components.hottub_manager.observation_cycle import ProgramSnapshot
from custom_components.hottub_manager.supervised_test import Evidence
from custom_components.hottub_manager.target_program import TargetProgram
from test_controller_program import Transport,Journal


class DemandReleaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=100
        self.transport=Transport()
        self.transport.source_identity="registry-source-a"
        self.journal=Journal()
        self.gate_clear=True
        self.release_clear=ReleaseEvidence(True,True,True,"registry-source-a")
        self.program=TargetProgram("climate.spa",100,35.5,38.5,"planned_preheat",1,2,"booking")
        self.release_actors=[]
        async def gate_evidence(actor):
            return GateEvidence(actor=="admin",self.gate_clear,True,True,True,"climate.spa")
        self.gate=CommissioningGate(SimpleNamespace(async_save=AsyncMock()),"climate.spa",
            lambda:self.now,gate_evidence)
        async def program(): return self.program
        async def supervised(actor): return Evidence(actor=="admin",True,True,True,True,True)
        async def release(actor):
            self.release_actors.append(actor)
            return self.release_clear
        self.runtime=ControllerRuntime(self.transport,self.journal,self.gate,supervised,
            lambda:self.now,program_reader=program,program_current=lambda p:p==self.program,
            release_evidence=release,
            automatic_current=lambda actor,source:actor=="admin" and source=="registry-source-a",
            release_current=lambda actor,source:actor=="admin" and
                isinstance(self.release_clear,ReleaseEvidence) and self.release_clear.permits(source))
        self.original_send=self.transport.set_temperature
        async def guarded_send(target,**kwargs):
            if not self.runtime.transmission_current():
                raise PreTransmissionRejected("Final authorization changed")
            await self.original_send(target,**kwargs)
        self.transport.set_temperature=guarded_send

    async def supervised(self):
        permit=await self.runtime.prepare("admin",35.5)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")

    async def armed(self,*,heated=True):
        await self.supervised()
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        if heated:
            self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
            self.program=replace(self.program,before=38.5)

    async def failed_plan(self):
        self.program=None
        return await self.runtime.run_automatic()

    async def test_water_change_pauses_without_releasing_or_disarming(self):
        await self.armed()
        epoch=self.runtime.automatic_epoch
        self.program=None
        self.runtime.program_status=lambda:ProgramSnapshot("water_change","climate.spa",1)
        result=await self.runtime.run_automatic()
        self.assertEqual(result.status,"source_paused")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertIs(self.runtime.automatic_epoch,epoch)
        self.assertEqual(self.release_actors,[])

    async def test_plan_failure_releases_owned_demand_without_thermal_fields(self):
        await self.armed()
        self.transport.water=None
        self.transport.heating=None
        result=await self.failed_plan()
        self.assertEqual(result.status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertFalse(self.transport.thermal_requirements[-1])
        self.assertIsNone(self.gate.actor)
        self.assertIsNone(self.runtime.automatic_baseline)
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["last_acknowledged_target"]),("standby",28))
        self.assertEqual((status["release_reason"],status["release_status"]),
            ("program_unavailable","acknowledged"))
        self.assertEqual(status["source"],"registry-source-a")
        self.assertEqual(self.release_actors,["admin"]*3)
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")

    async def test_lost_heating_readiness_uses_independent_release_permission(self):
        await self.armed()
        self.gate_clear=False
        result=await self.runtime.run_automatic()
        self.assertEqual(result.status,"demand_released")
        self.assertEqual(self.runtime.demand_status()["release_reason"],"authorization_changed")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_missing_thermal_report_can_release_when_program_still_exists(self):
        await self.armed()
        self.transport.water=None
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.runtime.demand_status()["release_reason"],"automatic_source_unverified")

    async def test_bounded_refresh_waits_until_its_deadline_then_releases(self):
        await self.armed()
        self.program=None
        self.runtime.program_status=lambda:ProgramSnapshot("refreshing","climate.spa",1,
            started=100,deadline=115)
        self.now=114.9
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertEqual(self.release_actors,[])
        self.now=115
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")

    async def test_wrong_baseline_programs_cannot_extend_owned_demand_forever(self):
        await self.armed()
        # A current, otherwise valid plan still refers to the pre-write target.
        self.program=replace(self.program,before=35.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.assertTrue(self.runtime.demand_status()["observation_deferred"])
        for now in (130,144.9):
            self.now=now
            self.program=replace(self.program,observed=now)
            self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.now=145
        self.program=replace(self.program,observed=145,before=38.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertFalse(self.runtime.demand_status()["observation_deferred"])

    async def test_matching_baseline_before_deadline_clears_wait(self):
        await self.armed()
        self.program=replace(self.program,before=35.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.now=144
        self.program=replace(self.program,before=38.5,observed=144)
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertFalse(self.runtime.demand_status()["observation_deferred"])
        self.now=146
        self.program=replace(self.program,target=28,reason="standby",observed=146)
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_refresh_cannot_extend_a_baseline_wait(self):
        await self.armed()
        self.program=replace(self.program,before=35.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.now=140
        self.program=None
        self.runtime.program_status=lambda:ProgramSnapshot("refreshing","climate.spa",1,
            started=140,deadline=155)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.now=145
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_matching_program_arriving_after_awaited_deadline_cannot_revive(self):
        await self.armed()
        self.program=replace(self.program,before=35.5)
        self.assertEqual((await self.runtime.run_automatic()).status,"awaiting_observation")
        self.now=144
        async def late():
            self.now=145
            self.program=replace(self.program,before=38.5,observed=145)
            return self.program
        self.runtime.program_reader=late
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_denied_or_malformed_independent_evidence_never_retries(self):
        for evidence in (None,True,ReleaseEvidence(1,True,True,"registry-source-a"),
                ReleaseEvidence(False,True,True,"registry-source-a"),
                ReleaseEvidence(True,False,True,"registry-source-a"),
                ReleaseEvidence(True,True,False,"registry-source-a"),
                ReleaseEvidence(True,True,True,"climate.spa")):
            with self.subTest(evidence=evidence):
                self.setUp()
                await self.armed()
                self.release_clear=evidence
                self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
                self.assertEqual(self.runtime.demand_status()["state"],"review_required")
                self.release_clear=ReleaseEvidence(True,True,True,"registry-source-a")
                self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
                self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_external_targets_including_standby_are_never_claimed(self):
        for target in (37,28):
            with self.subTest(target=target):
                self.setUp()
                await self.armed()
                self.transport.target=target
                result=await self.failed_plan()
                self.assertEqual(result.status,"external_target_changed")
                self.assertEqual(self.runtime.demand_status()["state"],"external_override")
                self.assertEqual(self.transport.sent,[35.5,38.5])
                self.assertEqual(self.release_actors,[])

    async def test_manual_change_during_release_authorization_relinquishes_claim(self):
        await self.armed()
        async def change(actor):
            self.transport.target=28
            return self.release_clear
        self.runtime.release_evidence=change
        self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["external_target"]),("external_override",28))
        self.assertEqual(status["last_acknowledged_target"],38.5)
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_changed_source_cannot_relabel_or_release_history(self):
        await self.armed()
        self.transport.source_identity="registry-source-b"
        self.assertEqual((await self.failed_plan()).status,"authorization_changed")
        self.assertEqual(self.runtime.demand_status()["source"],"registry-source-a")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_standalone_test_and_restarted_history_have_no_release_claim(self):
        await self.supervised()
        self.assertEqual((await self.failed_plan()).status,"automatic_disarmed")
        # A new runtime receives the existing journal, not volatile ownership.
        fresh=ControllerRuntime(self.transport,self.journal,self.gate,self.runtime.evidence,
            lambda:self.now,release_evidence=self.runtime.release_evidence)
        self.assertEqual((await fresh.run_automatic()).status,"automatic_disarmed")
        self.assertIsNone(fresh.acknowledged_demand)
        self.assertEqual(self.transport.sent,[35.5])

    async def test_explicit_revocation_cannot_be_reinterpreted_as_failed_plan(self):
        await self.armed()
        self.runtime.revoke()
        self.assertEqual((await self.failed_plan()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertEqual(self.release_actors,[])

    async def test_pending_or_faulted_operations_block_release(self):
        for pending in (False,True):
            with self.subTest(pending=pending):
                self.setUp()
                await self.armed()
                if pending:
                    self.journal.record={"operation":"uncertain","target":39}
                else:
                    self.runtime.supervised.actuator.faulted=True
                result=await self.failed_plan()
                self.assertIn(result.status,("program_unavailable","demand_release_withheld"))
                self.assertEqual(self.transport.sent,[35.5,38.5])
                self.assertEqual(self.runtime.demand_status()["state"],"uncertain")

    async def test_cancel_while_independent_evidence_is_awaited_blocks_transmission(self):
        await self.armed()
        entered,resume=asyncio.Event(),asyncio.Event()
        async def evidence(actor):
            entered.set()
            await resume.wait()
            return self.release_clear
        self.runtime.release_evidence=evidence
        run=asyncio.create_task(self.failed_plan())
        await entered.wait()
        cancel=asyncio.create_task(self.runtime.cancel())
        await asyncio.sleep(0)
        resume.set()
        self.assertEqual((await run).status,"demand_release_withheld")
        await cancel
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_cancel_during_durable_release_intent_records_not_sent(self):
        await self.armed()
        async def cancel(): self.runtime.revoke()
        self.journal.after_begin=cancel
        self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
        self.assertEqual(self.journal.completed[-1],"not_sent")
        self.assertFalse(await self.journal.pending())
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_external_change_during_durable_release_intent_is_not_overwritten(self):
        await self.armed()
        async def change(): self.transport.target=37
        self.journal.after_begin=change
        self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
        self.assertEqual(self.journal.completed[-1],"not_sent")
        self.assertEqual(self.runtime.demand_status()["state"],"external_override")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_deadline_and_source_change_at_final_send_block_after_authorization(self):
        for change in ("deadline","backwards","source","cancel","writer","admin","configuration"):
            with self.subTest(change=change):
                self.setUp()
                await self.armed()
                guarded=self.transport.set_temperature
                async def send(target,**kwargs):
                    if change=="deadline": self.now=115
                    elif change=="backwards": self.now=99
                    elif change=="source": self.transport.source_identity="registry-source-b"
                    elif change=="cancel": self.runtime.revoke()
                    elif change=="writer": self.release_clear=replace(self.release_clear,writers_suspended=False)
                    elif change=="admin": self.release_clear=replace(self.release_clear,administrator=False)
                    else: self.release_clear=replace(self.release_clear,configuration_current=False)
                    await guarded(target,**kwargs)
                self.transport.set_temperature=send
                self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
                self.assertEqual(self.runtime.demand_status()["release_status"],"pre_transmission_rejected")
                self.assertEqual(self.journal.completed[-1],"not_sent")
                self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_native_mode_or_incompatible_physical_read_blocks_release(self):
        for fields in ({"native_mode":"rest"},{"fresh":False},{"celsius":False},{"step":1}):
            with self.subTest(fields=fields):
                self.setUp()
                await self.armed()
                original=self.transport.read
                async def read(): return replace(await original(),**fields)
                self.transport.read=read
                self.gate_clear=False
                self.assertEqual((await self.runtime.run_automatic()).status,"demand_release_withheld")
                self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_journal_save_failure_never_transmits_release(self):
        await self.armed()
        async def failed_save(): raise OSError("Uncertain durable save")
        self.journal.after_begin=failed_save
        self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
        self.assertEqual(self.runtime.demand_status()["state"],"uncertain")
        self.assertEqual(self.journal.record["target"],28)
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_readback_timeout_keeps_uncertainty_without_retry(self):
        await self.armed()
        self.transport.wait_readback=AsyncMock(side_effect=TimeoutError())
        self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
        status=self.runtime.demand_status()
        self.assertEqual((status["state"],status["last_acknowledged_target"]),("uncertain",38.5))
        self.assertEqual(status["release_status"],"write_uncertain")
        self.assertEqual(self.journal.record["target"],28)
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_real_acknowledgement_after_cancel_updates_history_without_rearming(self):
        await self.armed()
        async def ack(operation,target):
            self.runtime.revoke()
            return await self.transport.read()
        self.transport.wait_readback=ack
        self.assertEqual((await self.failed_plan()).status,"demand_released")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],28)
        self.assertIsNone(self.runtime.automatic_baseline)
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")

    async def test_task_cancel_during_release_readback_retains_uncertain_intent(self):
        await self.armed()
        self.transport.wait_readback=AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError): await self.failed_plan()
        self.assertEqual(self.runtime.demand_status()["state"],"uncertain")
        self.assertEqual(self.runtime.demand_status()["release_status"],"cancelled")
        self.assertEqual(self.journal.record["target"],28)
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_concurrent_runs_can_only_release_once(self):
        await self.armed()
        self.program=None
        results=await asyncio.gather(self.runtime.run_automatic(),self.runtime.run_automatic())
        self.assertEqual([r.status for r in results],["demand_released","automatic_disarmed"])
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_invalid_clocks_never_create_release_permission(self):
        for now in (float("nan"),float("inf"),-1,True):
            with self.subTest(now=now):
                self.setUp()
                await self.armed()
                self.now=now
                self.assertEqual((await self.failed_plan()).status,"program_unavailable")
                self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_lost_thermal_evidence_after_unsent_heating_intent_releases_once(self):
        await self.armed(heated=False)
        async def missing(): self.transport.water=None
        self.journal.after_begin=missing
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.journal.completed,["acknowledged","not_sent","acknowledged"])
        self.assertEqual(self.transport.sent,[35.5,28])

    async def test_default_runtime_has_no_release_authorization(self):
        await self.armed()
        self.runtime.release_evidence=None
        self.assertEqual((await self.failed_plan()).status,"program_unavailable")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_async_evidence_alone_cannot_enable_release_without_final_guard(self):
        await self.armed()
        self.runtime.release_current=None
        self.assertEqual((await self.failed_plan()).status,"program_unavailable")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_failed_or_nonboolean_final_guard_blocks_release(self):
        for guard in (lambda actor,source:1,lambda actor,source:None,
                      lambda actor,source:1/0):
            with self.subTest(guard=guard):
                self.setUp()
                await self.armed()
                self.runtime.release_current=guard
                self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
                self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_real_transport_rechecks_changes_during_final_awaited_frame(self):
        from custom_components.hottub_manager.spa_transport import Frame,SpaTransport
        for change in ("writer","manual","deadline"):
            with self.subTest(change=change):
                self.setUp()
                await self.armed()
                physical=38.5
                sequence=0
                final_read=False
                changed=False
                sent=[]

                async def frames():
                    nonlocal physical,sequence,changed
                    await asyncio.sleep(0)
                    sequence+=1
                    self.now+=.01
                    if final_read and not changed:
                        changed=True
                        if change=="writer":
                            self.release_clear=replace(self.release_clear,writers_suspended=False)
                        elif change=="manual":
                            physical=37
                        else:
                            self.now+=16
                    return Frame(sequence,self.now,physical,26.5,40,True,
                        "Celsius","High",native_mode="ready")

                async def send(target):
                    nonlocal physical
                    if not self.runtime.transmission_current():
                        raise PreTransmissionRejected("Final release permission changed")
                    sent.append(target)
                    physical=target

                transport=SpaTransport(frames,send,lambda:self.now,require_native_ready=True)
                transport.source_identity="registry-source-a"
                set_temperature=transport.set_temperature

                async def marked_send(target,**kwargs):
                    nonlocal final_read
                    # Exercise the actual SpaTransport final awaited frame,
                    # independently of how many earlier authorization reads ran.
                    final_read=True
                    try:
                        return await set_temperature(target,**kwargs)
                    finally:
                        final_read=False

                transport.set_temperature=marked_send
                self.runtime.transport=transport
                self.runtime.supervised.transport=transport
                self.runtime.supervised.actuator.transport=transport
                self.assertEqual((await self.failed_plan()).status,"demand_release_withheld")
                self.assertTrue(changed)
                self.assertEqual(sent,[])
                self.assertEqual(self.runtime.demand_status()["release_status"],
                    "pre_transmission_rejected")
                self.assertEqual(self.journal.completed[-1],"not_sent")
                self.assertFalse(await self.journal.pending())
                self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],38.5)

    async def _native_standby_armed(self):
        self.runtime.strategy="native"
        self.transport.target=28.5
        permit=await self.runtime.prepare("admin",28)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")
        self.program=replace(self.program,before=28,target=28,reason="standby",strategy="native")
        self.assertTrue(await self.runtime.arm_automatic("admin"))

    async def test_native_standby_source_pause_recovers_without_recommissioning(self):
        await self._native_standby_armed()
        epoch=self.runtime.automatic_epoch
        read=self.transport.read
        async def stale():
            return replace(await read(),fresh=False)
        self.transport.read=stale
        self.gate_clear=False
        for _ in range(3):
            self.assertEqual((await self.runtime.run_automatic()).status,"source_paused")
            self.assertIs(self.runtime.automatic_epoch,epoch)
            self.assertEqual(self.transport.sent,[28])
        self.transport.read=read
        self.gate_clear=True
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertIs(self.runtime.automatic_epoch,epoch)
        self.assertEqual(self.transport.sent,[28])

    async def test_native_standby_pause_does_not_ignore_conflicting_authority(self):
        await self._native_standby_armed()
        read=self.transport.read
        async def stale():
            return replace(await read(),fresh=False)
        self.transport.read=stale
        self.gate_clear=False
        self.release_clear=None
        self.assertEqual((await self.runtime.run_automatic()).status,"authorization_changed")
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual(self.transport.sent,[28])

    async def test_native_standby_manual_turn_down_resumes_current_plan_after_thirty_minutes(self):
        await self._native_standby_armed()
        epoch=self.runtime.automatic_epoch
        self.transport.target=26.5
        self.program=replace(self.program,before=26.5,target=28,reason="standby_restore")
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.runtime.demand_status()["manual_hold_remaining_seconds"],1800)
        self.now+=1799
        self.program=replace(self.program,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],28)
        self.assertEqual(self.transport.sent,[28])
        self.now+=1
        self.program=replace(self.program,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[28,28])
        self.assertIs(self.runtime.automatic_epoch,epoch)
        self.assertFalse(self.runtime.demand_status()["manual_hold"])

    async def test_native_manual_turn_up_and_second_adjustment_reset_timer(self):
        await self._native_standby_armed()
        self.transport.target=37
        self.program=replace(self.program,before=37)
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.now+=1700
        self.transport.target=36
        self.program=replace(self.program,before=36,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.runtime.demand_status()["manual_hold_remaining_seconds"],1800)
        self.now+=100
        self.program=replace(self.program,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.transport.sent,[28])
        self.now+=1700
        self.program=replace(self.program,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[28,28])

    async def test_native_manual_hold_waits_for_fresh_current_plan(self):
        await self._native_standby_armed()
        self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="current")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.transport.target=28
        self.program=replace(self.program,before=28)
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.now+=1800
        self.program=None
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.transport.sent,[28,38.5])
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],38.5)
        self.program=TargetProgram("climate.spa",self.now,28,38.5,"planned_preheat",1,2,"current","native")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[28,38.5,38.5])

    async def test_manual_matching_plan_does_not_fabricate_acknowledged_command(self):
        await self._native_standby_armed()
        self.transport.target=38.5
        self.program=replace(self.program,before=38.5,target=38.5,reason="planned_preheat",booking="current")
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.now+=1800
        self.program=replace(self.program,observed=self.now)
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],28)
        self.assertFalse(self.runtime.demand_status()["manual_hold"])
        self.assertEqual(self.transport.sent,[28])

    async def test_native_manual_hold_cannot_write_after_explicit_cancel(self):
        await self._native_standby_armed()
        self.transport.target=26.5
        self.program=replace(self.program,before=26.5,reason="standby_restore")
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        await self.runtime.cancel()
        self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="next")
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[28])
