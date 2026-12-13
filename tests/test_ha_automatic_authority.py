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
