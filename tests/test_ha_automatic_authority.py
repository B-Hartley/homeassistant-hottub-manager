"""Exercise the real controller with HA-style independent authority evidence."""
import asyncio
import unittest
from datetime import datetime,timedelta,timezone
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

from custom_components.hottub_manager.actuator import PreTransmissionRejected
from custom_components.hottub_manager.commissioning_gate import CommissioningGate
from custom_components.hottub_manager.controller_runtime import ControllerRuntime
from custom_components.hottub_manager.ha_automatic_authority import AutomaticAuthority
from custom_components.hottub_manager.supervised_test import Evidence
from custom_components.hottub_manager.target_program import TargetProgram
from test_controller_program import Transport,Journal


class AuthorityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock=100.
        self.now=datetime(2026,12,13,12,tzinfo=timezone.utc)
        self.source="registry-source"
        self.config_current=True
        self.ready=True
        self.user=SimpleNamespace(id="admin",is_admin=True,is_active=True)
        def state(value,**attrs):
            return SimpleNamespace(state=value,attributes={
                "source_updated_at":self.now.isoformat(),**attrs})
        self.states={"automation.writer":state("off",current=0),
            "script.writer":state("off",current=0),
            "binary_sensor.outage":state("off"),
            "binary_sensor.down":state("off"),
            "climate.spa":state("heat",temperature=36)}
        self.entry=SimpleNamespace(options={
            "commissioning_inventory_reviewed":True,
            "commissioning_writers":["automation.writer","script.writer"],
            "outage_entity":"binary_sensor.outage","power_down_entity":"binary_sensor.down"})
        self.hass=SimpleNamespace(states=self.states,auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=self.user)))
        self.transport=Transport()
        self.transport.source_identity=self.source
        self.grid=AsyncMock(return_value=None)
        self.journal=Journal()
        self.program=TargetProgram("climate.spa",100,35.5,38.5,"planned_preheat",1,2,"booking")
        self.authority=AutomaticAuthority(self.hass,self.entry,self.transport,
            "climate.spa",lambda:self.clock,lambda:self.now,self.grid,
            configuration_current=lambda:self.config_current,review_ready=lambda:self.ready,
            proof_reader=lambda:self.runtime.supervised_pass)
        self.gate=CommissioningGate(SimpleNamespace(async_save=AsyncMock()),
            "climate.spa",lambda:self.clock,self.authority.evidence)
        async def supervised(actor):
            return Evidence(actor=="admin",True,True,True,True,True)
        async def program():
            return self.program
        self.runtime=ControllerRuntime(self.transport,self.journal,self.gate,
            supervised,lambda:self.clock,program_reader=program,
            program_current=lambda p:p==self.program,automatic_current=self.authority.current,
            release_evidence=self.authority.release_evidence,release_current=self.authority.release_current)
        original_send=self.transport.set_temperature
        async def send(target,**kwargs):
            if not self.runtime.transmission_current():
                raise PreTransmissionRejected("Final authorization withdrawn")
            await original_send(target,**kwargs)
            self.states["climate.spa"].attributes["temperature"]=target
        self.transport.set_temperature=send

    async def supervised(self):
        permit=await self.runtime.prepare("admin",35.5)
        self.assertEqual((await self.runtime.execute("admin",permit.token)).status,"acknowledged")

    async def armed(self):
        await self.supervised()
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))

    async def heated(self):
        await self.armed()
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.program=replace(self.program,before=38.5)

    async def test_readiness_alone_cannot_authorize_even_an_admin(self):
        self.assertFalse(await self.authority.review("admin"))
        self.assertIsNone(await self.authority.evidence("admin"))
        self.assertIsNone(await self.authority.release_evidence("admin"))
        self.assertFalse(self.authority.current("admin",self.source))
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertEqual(self.transport.sent,[])

    async def test_review_requires_same_actor_proof_and_current_readiness(self):
        await self.supervised()
        self.assertFalse(await self.authority.review("other"))
        self.ready=False
        self.assertFalse(await self.authority.review("admin"))
        self.ready=True
        self.states["climate.spa"].attributes["temperature"]=36
        self.assertFalse(await self.authority.review("admin"))
        self.states["climate.spa"].attributes["temperature"]=35.5
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(self.authority.current("admin",self.source))
        self.assertFalse(self.authority.current("other",self.source))

    async def test_review_does_not_grant_authority_until_all_checks_finish(self):
        await self.supervised()
        calls=0
        def ready():
            nonlocal calls
            calls+=1
            if calls==2:
                self.assertFalse(self.authority.current("admin",self.source))
                self.assertFalse(self.authority.release_current("admin",self.source))
                return False
            return True
        self.authority.review_ready=ready
        self.assertFalse(await self.authority.review("admin"))
        self.assertFalse(self.authority.reviewed)
        self.assertIsNone(self.authority.actor)

    async def test_revocation_during_review_cannot_restore_authority(self):
        await self.supervised()
        entered,resume=asyncio.Event(),asyncio.Event()
        async def grid():
            entered.set()
            await resume.wait()
        self.authority.grid_reader=grid
        task=asyncio.create_task(self.authority.review("admin"))
        await entered.wait()
        self.authority.revoke()
        resume.set()
        self.assertFalse(await task)
        self.assertFalse(self.authority.current("admin",self.source))
        self.assertFalse(self.authority.release_current("admin",self.source))

    async def test_review_cancelled_before_completion_revokes(self):
        await self.supervised()
        entered=asyncio.Event()
        async def user(actor):
            entered.set()
            await asyncio.Event().wait()
        self.hass.auth.async_get_user.side_effect=user
        task=asyncio.create_task(self.authority.review("admin"))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(self.authority.actor)
        self.assertFalse(self.authority.reviewed)

    async def test_final_guard_checks_expiry_source_configuration_admin_and_writers(self):
        for change in ("expiry","backwards","wrong_source","config","admin","writer","target"):
            with self.subTest(change=change):
                self.setUp()
                await self.armed()
                self.assertTrue(self.authority.current("admin",self.source))
                if change=="expiry":
                    self.clock+=5
                elif change=="backwards":
                    self.clock-=1
                elif change=="wrong_source":
                    self.transport.source_identity="replacement"
                elif change=="config":
                    self.config_current=False
                elif change=="admin":
                    self.user.is_active=False
                elif change=="writer":
                    self.states["script.writer"].attributes["current"]=1
                else:
                    self.states["climate.spa"].attributes["temperature"]=37
                self.assertFalse(self.authority.current("admin",self.source))
                self.assertEqual(self.transport.sent,[35.5])

    async def test_expired_direct_grid_evidence_denies_heating(self):
        await self.supervised()
        self.entry.options["outage_inverted"]=True
        self.states["binary_sensor.outage"].state="on"
        del self.states["binary_sensor.outage"].attributes["source_updated_at"]
        self.grid.return_value={"entity":"binary_sensor.outage",
            "method":"powerwall_direct_grid_status","status":"fresh","age_seconds":4.5}
        self.assertTrue(await self.authority.review("admin"))
        self.clock+=.6
        self.assertFalse(self.authority.current("admin",self.source))
        self.assertTrue(self.authority.release_current("admin",self.source))

    async def test_grid_failure_clears_heating_sample_but_can_release_owned_demand(self):
        await self.heated()
        self.grid.side_effect=OSError("Grid evidence offline")
        self.states["binary_sensor.outage"].state="on"
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertEqual(self.journal.completed,["acknowledged"]*3)
        self.assertFalse(self.authority.current("admin",self.source))
        self.assertIsNone(self.runtime.automatic_epoch)

    async def test_failed_heating_and_expired_user_can_refresh_release(self):
        await self.heated()
        self.clock+=6
        self.states["binary_sensor.down"].state="on"
        self.assertFalse(self.authority.release_current("admin",self.source))
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_released")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_no_release_when_competing_writer_reenabled(self):
        await self.heated()
        self.states["automation.writer"].state="on"
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_release_withheld")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.assertTrue(self.runtime.demand_status()["review_required"])

    async def test_admin_revoked_during_final_release_never_sends(self):
        await self.heated()
        self.states["binary_sensor.down"].state="on"
        send=self.transport.set_temperature
        async def revoked(target,**kwargs):
            self.user.is_admin=False
            await send(target,**kwargs)
        self.transport.set_temperature=revoked
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_release_withheld")
        self.assertEqual(self.journal.completed[-1],"not_sent")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_source_or_proof_changes_during_review_are_rejected(self):
        for change in ("source","proof"):
            with self.subTest(change=change):
                self.setUp()
                await self.supervised()
                async def grid():
                    if change=="source":
                        self.transport.source_identity="new"
                    else:
                        self.runtime.supervised_pass=None
                self.authority.grid_reader=grid
                self.assertFalse(await self.authority.review("admin"))
                self.assertFalse(self.authority.release_current("admin",self.source))
                self.assertEqual(self.transport.sent,[35.5])

    async def native_heated(self):
        self.runtime.strategy="native"
        self.authority.allow_planned_pause=True
        self.runtime.planned_pause_current=self.authority.pause_current
        self.program=replace(self.program,strategy="native")
        await self.heated()

    async def test_known_power_down_pauses_once_and_resumes_current_full_target(self):
        await self.native_heated()
        epoch=self.runtime.automatic_epoch
        self.states["binary_sensor.down"].state="on"
        self.assertEqual((await self.runtime.run_automatic()).status,"grid_paused")
        self.assertIs(self.runtime.automatic_epoch,epoch)
        self.assertEqual(self.runtime.automatic_baseline,28)
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.assertEqual((await self.runtime.run_automatic()).status,"grid_paused")
        self.assertFalse(self.authority.current("admin",self.source))
        self.assertTrue(self.authority.pause_current("admin",self.source))
        self.assertEqual(self.transport.sent,[35.5,38.5,28])
        self.program=replace(self.program,before=28)
        self.states["binary_sensor.down"].state="off"
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertIs(self.runtime.automatic_epoch,epoch)
        self.assertEqual(self.transport.sent,[35.5,38.5,28,38.5])
        self.assertIsNone(self.runtime.release_status)
        self.assertIsNone(self.runtime.release_reason)

    async def test_cancelled_booking_does_not_resume_old_target(self):
        await self.native_heated()
        self.states["binary_sensor.down"].state="on"
        self.assertEqual((await self.runtime.run_automatic()).status,"grid_paused")
        self.program=replace(self.program,before=28,target=28,reason="standby",booking=None)
        self.states["binary_sensor.down"].state="off"
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_unknown_or_outage_while_paused_disarms_without_resume(self):
        for key,value in (("binary_sensor.down","unavailable"),("binary_sensor.outage","on")):
            with self.subTest(key=key):
                self.setUp()
                await self.native_heated()
                self.states["binary_sensor.down"].state="on"
                self.assertEqual((await self.runtime.run_automatic()).status,"grid_paused")
                self.states[key].state=value
                self.assertEqual((await self.runtime.run_automatic()).status,"authorization_changed")
                self.assertIsNone(self.runtime.automatic_epoch)
                self.states["binary_sensor.down"].state=self.states["binary_sensor.outage"].state="off"
                self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
                self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_planned_pause_detects_external_override_and_never_rewrites(self):
        await self.native_heated()
        self.states["binary_sensor.down"].state="on"
        self.assertEqual((await self.runtime.run_automatic()).status,"grid_paused")
        self.transport.target=37
        self.states["climate.spa"].attributes["temperature"]=37
        self.assertEqual((await self.runtime.run_automatic()).status,"source_paused")
        self.assertIsNotNone(self.runtime.automatic_epoch)
        self.assertEqual(self.transport.sent,[35.5,38.5,28])

    async def test_planned_pause_failed_release_disarms_and_is_not_retried(self):
        await self.native_heated()
        self.states["binary_sensor.down"].state="on"
        send=self.transport.set_temperature
        async def revoked(target,**kwargs):
            self.user.is_admin=False
            await send(target,**kwargs)
        self.transport.set_temperature=revoked
        self.assertEqual((await self.runtime.run_automatic()).status,"demand_release_withheld")
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual((await self.runtime.run_automatic()).status,"automatic_disarmed")
        self.assertEqual(self.transport.sent,[35.5,38.5])

    async def test_grid_pause_cannot_grant_initial_review(self):
        self.authority.allow_planned_pause=True
        await self.supervised()
        self.states["binary_sensor.down"].state="on"
        self.assertFalse(await self.authority.review("admin"))
        self.assertFalse(self.authority.pause_current("admin",self.source))
        self.assertFalse(await self.runtime.arm_automatic("admin"))

    def configure_restart(self):
        self.runtime.strategy="native"
        self.authority.allow_planned_pause=True
        self.authority.proof_reader=lambda:self.runtime.acceptance_proof
        self.transport.target=28
        self.states["climate.spa"].attributes["temperature"]=28
        self.program=replace(self.program,before=28,target=28,reason="standby",booking=None,strategy="native")
        self.journal.acknowledged_record=AsyncMock(return_value={"source":self.source,
            "operation":"previous-standby","target":28})

    async def test_standby_reacceptance_is_not_a_new_physical_test_or_automatic_start(self):
        self.configure_restart()
        self.assertFalse(await self.runtime.arm_automatic("admin"))
        self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
        self.assertIsNone(self.runtime.supervised_pass)
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual(self.transport.sent,[])
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertIsNone(self.runtime.restart_pass)
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertEqual(self.transport.sent,[])
        self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="booking")
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[38.5])

    async def test_standby_reacceptance_blocks_uncertain_or_nonstandby_sources(self):
        for condition in ("pending","physical","history","source","evidence","strategy"):
            with self.subTest(condition=condition):
                self.setUp()
                self.configure_restart()
                if condition=="pending":
                    self.journal.record={"operation":"pending"}
                elif condition=="physical":
                    self.transport.target=37
                elif condition=="history":
                    self.journal.acknowledged_record.return_value["target"]=27.5
                elif condition=="source":
                    self.journal.acknowledged_record.return_value["source"]="changed"
                elif condition=="evidence":
                    self.runtime.evidence=AsyncMock(return_value=Evidence(True,True,True,False,True,True))
                else:
                    self.runtime.strategy="optimized"
                self.assertFalse(await self.runtime.prepare_reacceptance("admin"))
                self.assertIsNone(self.runtime.acceptance_proof)
                self.assertEqual(self.transport.sent,[])

    async def test_cancellation_during_standby_reacceptance_discards_proof(self):
        self.configure_restart()
        entered,release=asyncio.Event(),asyncio.Event()
        async def evidence(actor):
            entered.set()
            await release.wait()
            return Evidence(True,True,True,True,True,True)
        self.runtime.evidence=evidence
        task=asyncio.create_task(self.runtime.prepare_reacceptance("admin"))
        await entered.wait()
        self.runtime.revoke()
        release.set()
        self.assertFalse(await task)
        self.assertIsNone(self.runtime.acceptance_proof)
        self.assertEqual(self.transport.sent,[])

    async def test_local_standby_reacceptance_does_not_require_camera_timestamp(self):
        self.configure_restart()
        self.runtime.evidence=AsyncMock(return_value=Evidence(True,True,True,False,False,True))
        self.runtime.local_evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
        self.assertFalse(await self.runtime.prepare_reacceptance("admin"))
        self.runtime.local_evidence.assert_not_awaited()
        self.assertTrue(await self.runtime.prepare_reacceptance("admin",locally_witnessed=True))
        self.runtime.local_evidence.assert_awaited_once_with("admin")
        self.assertIsNone(self.runtime.supervised_pass)
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual(self.transport.sent,[])
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertEqual(self.transport.sent,[])

    async def test_local_reacceptance_does_not_override_journal_or_physical_state(self):
        for condition in ("pending","physical","history","local","no_reader","bad_flag"):
            with self.subTest(condition=condition):
                self.setUp()
                self.configure_restart()
                self.runtime.local_evidence=AsyncMock(return_value=Evidence(True,True,True,True,True,True))
                if condition=="pending":
                    self.journal.record={"operation":"pending"}
                elif condition=="physical":
                    self.transport.target=37
                elif condition=="history":
                    self.journal.acknowledged_record.return_value["target"]=27.5
                elif condition=="local":
                    self.runtime.local_evidence.return_value=Evidence(True,True,True,False,True,True)
                elif condition=="no_reader":
                    self.runtime.local_evidence=None
                self.assertFalse(await self.runtime.prepare_reacceptance(
                    "admin",locally_witnessed=1 if condition=="bad_flag" else True))
                self.assertIsNone(self.runtime.acceptance_proof)
                self.assertEqual(self.transport.sent,[])

    def configure_elevated_restart(self):
        self.configure_restart()
        self.transport.target=38.5
        self.states["climate.spa"].attributes["temperature"]=38.5
        self.program=replace(self.program,before=38.5,target=38.5,
                             reason="planned_preheat",booking="booking")
        self.journal.acknowledged_record.return_value={
            "source":self.source,"operation":"previous-heat","target":38.5}

    async def test_elevated_reacceptance_reuses_acknowledged_booking_without_test_write(self):
        self.configure_elevated_restart()
        self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
        self.assertEqual(self.runtime.acceptance_proof,("admin",38.5,"previous-heat"))
        self.assertIsNone(self.runtime.automatic_epoch)
        self.assertEqual(self.transport.sent,[])
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"already_set")
        self.assertEqual(self.transport.sent,[])

    async def test_elevated_reacceptance_can_return_to_standby_after_booking(self):
        self.configure_elevated_restart()
        self.program=replace(self.program,target=28,reason="standby",booking=None)
        self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[28])

    async def test_elevated_reacceptance_rejects_manual_override_or_different_booking(self):
        for condition in ("manual","different_booking","pending","grid","source"):
            with self.subTest(condition=condition):
                self.setUp()
                self.configure_elevated_restart()
                if condition=="manual":
                    self.transport.target=38
                    self.program=replace(self.program,before=38)
                    self.states["climate.spa"].attributes["temperature"]=38
                    expected="physical_setpoint_does_not_match_acknowledgement"
                elif condition=="different_booking":
                    self.program=replace(self.program,target=39)
                    expected="acknowledged_target_differs_from_booking"
                elif condition=="pending":
                    self.journal.record={"operation":"pending"}
                    expected="unresolved_operation"
                elif condition=="grid":
                    self.runtime.evidence=AsyncMock(return_value=Evidence(True,True,False,True,True,True))
                    expected="safety_checks: grid_clear"
                else:
                    self.journal.acknowledged_record.return_value["source"]="changed"
                    expected="acknowledgement_missing_or_source_changed"
                self.assertFalse(await self.runtime.prepare_reacceptance("admin"))
                self.assertEqual(self.runtime.reacceptance_blocker,expected)
                self.assertIsNone(self.runtime.acceptance_proof)
                self.assertEqual(self.transport.sent,[])

    async def test_persistent_standby_start_uses_live_booking_without_new_hold(self):
        self.configure_restart()
        self.transport.target=26.5
        self.states["climate.spa"].attributes["temperature"]=26.5
        self.program=replace(self.program,before=26.5,target=38.5,reason="planned_preheat",booking="next")
        self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin", persistent=True))
        status=self.runtime.demand_status()
        self.assertEqual(status["last_acknowledged_target"],28)
        self.assertEqual(status["external_target"],26.5)
        self.assertFalse(status["manual_hold"])
        self.assertEqual(self.transport.sent,[])
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[38.5])

    async def test_manual_low_reacceptance_preserves_acknowledged_history(self):
        self.configure_restart()
        self.transport.target=26.5
        self.states["climate.spa"].attributes["temperature"]=26.5
        self.program=replace(self.program,before=26.5,reason="standby_restore")
        self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
        self.assertEqual(self.runtime.acceptance_proof,("admin",26.5,"previous-standby"))
        self.assertTrue(await self.authority.review("admin"))
        self.assertTrue(await self.runtime.arm_automatic("admin"))
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],28)
        self.assertEqual(self.runtime.demand_status()["external_target"],26.5)
        self.assertEqual(self.transport.sent,[])
        self.clock+=1800
        self.now+=timedelta(seconds=1800)
        for entity in ("binary_sensor.outage","binary_sensor.down"):
            self.states[entity].attributes["source_updated_at"]=self.now.isoformat()
        self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="next",observed=self.clock)
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[38.5])

    async def test_native_manual_low_waits_for_ha_readback_agreement(self):
        await self.native_heated()
        self.transport.target=26.5
        self.program=replace(self.program,before=26.5,target=28,reason="standby_restore",booking=None)
        self.assertEqual((await self.runtime.run_automatic()).status,"source_paused")
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.states["climate.spa"].attributes["temperature"]=26.5
        self.assertEqual((await self.runtime.run_automatic()).status,"manual_hold")
        self.assertEqual(self.runtime.demand_status()["last_acknowledged_target"],38.5)
        self.assertEqual(self.transport.sent,[35.5,38.5])
        self.clock+=1800
        self.now+=timedelta(seconds=1800)
        for entity in ("binary_sensor.outage","binary_sensor.down"):
            self.states[entity].attributes["source_updated_at"]=self.now.isoformat()
        self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="next",observed=self.clock)
        self.assertEqual((await self.runtime.run_automatic()).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5,38.5,38.5])

    async def test_manual_hold_still_blocks_uncertain_journal_and_changed_writers(self):
        for reason in ("pending","writer"):
            with self.subTest(reason=reason):
                self.setUp()
                self.configure_restart()
                self.transport.target=26.5
                self.states["climate.spa"].attributes["temperature"]=26.5
                self.program=replace(self.program,before=26.5,reason="standby_restore")
                self.assertTrue(await self.runtime.prepare_reacceptance("admin"))
                self.assertTrue(await self.authority.review("admin"))
                self.assertTrue(await self.runtime.arm_automatic("admin"))
                if reason=="pending":
                    self.journal.record={"operation":"pending"}
                else:
                    self.states["automation.writer"].state="on"
                self.program=replace(self.program,target=38.5,reason="planned_preheat",booking="next")
                self.assertIn((await self.runtime.run_automatic()).status,("unresolved_operation","authorization_changed"))
                self.assertIsNone(self.runtime.automatic_epoch)
                self.assertEqual(self.transport.sent,[])
