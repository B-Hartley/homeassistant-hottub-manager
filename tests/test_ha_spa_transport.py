import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch,AsyncMock
import sys
import importlib
from types import ModuleType

from custom_components.hottub_manager.spa_transport import Frame

class BridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entity=SimpleNamespace(platform="spaclient",config_entry_id="entry",unique_id="spa")
        self.state=SimpleNamespace(state="off")
        registry=SimpleNamespace(async_get=lambda _:self.entity)
        self.hass=SimpleNamespace(states=SimpleNamespace(get=lambda _:self.state),
            config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C")),
            services=SimpleNamespace(async_call=AsyncMock()))
        self.frame=Frame(1,99,36,26.5,40,True,"Celsius","High",native_mode="ready")
        async def frames():
            return self.frame
        self.frames=frames
        ha=ModuleType("homeassistant")
        helpers=ModuleType("homeassistant.helpers")
        er=ModuleType("homeassistant.helpers.entity_registry")
        er.async_get=lambda _:registry
        helpers.entity_registry=er
        ha.helpers=helpers
        name="custom_components.hottub_manager.ha_spa_transport"
        # Isolate the bridge import from the real HA dependency and other tests.
        with patch.dict(sys.modules,{"homeassistant":ha,"homeassistant.helpers":helpers,
                                     "homeassistant.helpers.entity_registry":er}):
            previous=sys.modules.pop(name,None)
            try:
                self.create_transport=importlib.import_module(name).create_transport
            finally:
                sys.modules.pop(name,None)
                if previous is not None:
                    sys.modules[name]=previous

    def transport(self,**kwargs):
        return self.create_transport(self.hass,"climate.hot_tub",self.frames,lambda:100,**kwargs)

    async def test_same_identity_allowed(self):
        t=self.transport()
        self.entity=SimpleNamespace(platform="spaclient",config_entry_id="entry",unique_id="spa")
        self.assertTrue((await t.read()).fresh)
        await t.set_temperature(35.5)
        self.hass.services.async_call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.hot_tub","temperature":35.5},blocking=True)

    async def test_entry_replacement_blocks_send(self):
        t=self.transport()
        self.entity.config_entry_id="replacement"
        with self.assertRaises(ValueError):
            await t.set_temperature(35.5)
        self.hass.services.async_call.assert_not_awaited()

    async def test_unique_id_replacement_blocks_read(self):
        t=self.transport()
        self.entity.unique_id="other"
        with self.assertRaises(ValueError):
            await t.read()
        self.hass.services.async_call.assert_not_awaited()

    async def test_identity_change_during_frame_read(self):
        async def frames():
            self.entity.unique_id="other"
            return self.frame
        self.frames=frames
        t=self.transport()
        with self.assertRaises(ValueError):
            await t.set_temperature(35.5)
        self.hass.services.async_call.assert_not_awaited()

    async def test_unavailable_source_blocks_send(self):
        t=self.transport()
        self.state.state="unavailable"
        with self.assertRaises(ValueError):
            await t.set_temperature(35.5)
        self.hass.services.async_call.assert_not_awaited()

    async def test_target_changes_after_authorization(self):
        from dataclasses import replace
        t=self.transport()
        self.frame=replace(self.frame,target=37)
        with self.assertRaisesRegex(ValueError,"Physical target changed"):
            await t.set_temperature(35.5,expected_before=36)
        self.hass.services.async_call.assert_not_awaited()
        self.assertIsNone(t.sent)

    async def test_stale_or_disconnected_final_packet(self):
        from dataclasses import replace
        original=self.frame
        t=self.transport()
        for frame in (replace(original,received=80),replace(original,connected=False),None):
            self.frame=frame
            with self.assertRaises(ValueError):
                await t.set_temperature(35.5,expected_before=36)
            self.assertIsNone(t.sent)
        self.hass.services.async_call.assert_not_awaited()

    async def test_client_replacement_same_entity_id(self):
        from custom_components.hottub_manager.spa_frames import provider
        def client():
            return SimpleNamespace(get_control_status_snapshot=lambda:{
                "sequence":1,"received":99,"target":36,"minimum":26.5,"maximum":40,
                "connected":True,"scale":"Celsius","range_name":"High"})
        current=[client()]
        self.frames=provider(lambda:current[0],follow_replacements=False)
        t=self.transport()
        self.assertTrue((await t.read()).fresh)
        current[0]=client()
        with self.assertRaises(ValueError):
            await t.set_temperature(35.5,expected_before=36)
        self.hass.services.async_call.assert_not_awaited()

    async def test_final_packet_must_confirm_native_ready(self):
        from dataclasses import replace
        original=self.frame
        t=self.transport()
        for mode in (None,"rest","ready_in_rest","hold","standby","priming","unknown"):
            self.frame=replace(original,native_mode=mode)
            with self.assertRaisesRegex(ValueError,"Native Ready"):
                await t.set_temperature(35.5,expected_before=36)
            self.assertIsNone(t.sent)
        self.hass.services.async_call.assert_not_awaited()

    async def test_owned_setback_without_water_still_needs_final_ready_packet_and_baseline(self):
        from dataclasses import replace
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        t=self.transport()
        # Water/heater are unknown, but Ready mode and the physical target are
        # independently known. The runtime supplies the owned-before target.
        self.frame=replace(self.frame,water=None,heating=None,thermal_supported=True)
        original=self.frame
        for changed in (replace(original,native_mode="rest"),
                        replace(original,target=35.5),replace(original,received=80),
                        replace(original,connected=False),replace(original,range_name="Low")):
            self.frame=changed
            with self.assertRaises(PreTransmissionRejected):
                await t.set_temperature(28,expected_before=36,require_thermal=False)
        self.hass.services.async_call.assert_not_awaited()
        self.frame=original
        await t.set_temperature(28,expected_before=36,require_thermal=False)
        self.hass.services.async_call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.hot_tub","temperature":28},blocking=True)

    async def test_revocation_during_final_frame_read_is_definitely_not_sent(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        permitted=True
        async def frames():
            nonlocal permitted
            permitted=False
            return self.frame
        self.frames=frames
        t=self.transport(write_guard=lambda:permitted)
        with self.assertRaises(PreTransmissionRejected):
            await t.set_temperature(35.5,expected_before=36)
        self.hass.services.async_call.assert_not_awaited()

    async def test_guard_exception_is_definitely_not_sent(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        def guard():
            raise RuntimeError("owner unavailable")
        with self.assertRaises(PreTransmissionRejected):
            await self.transport(write_guard=guard).set_temperature(35.5,expected_before=36)
        self.hass.services.async_call.assert_not_awaited()

    async def test_service_failure_remains_ambiguous(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        self.hass.services.async_call.side_effect=ValueError("service may have sent")
        with self.assertRaises(ValueError) as caught:
            await self.transport().set_temperature(35.5,expected_before=36)
        self.assertNotIsInstance(caught.exception,PreTransmissionRejected)
        self.hass.services.async_call.assert_awaited_once()

    async def test_source_identity_survives_restart_but_not_replacement(self):
        t=self.transport()
        self.assertEqual(t.source_identity,self.transport().source_identity)
        self.entity.unique_id="replacement"
        self.assertNotEqual(t.source_identity,self.transport().source_identity)

    async def test_automatic_program_change_during_final_packet_read_never_enters_service(self):
        from dataclasses import replace
        from custom_components.hottub_manager.controller_runtime import ControllerRuntime
        from custom_components.hottub_manager.commissioning_gate import CommissioningGate,Evidence as GateEvidence
        from custom_components.hottub_manager.supervised_test import Evidence
        from custom_components.hottub_manager.target_program import TargetProgram
        for change in ("session_revision","inhibited","expired","authority_withdrawn"):
            with self.subTest(change=change):
                clock=[100.0]
                current_authority=[True]
                frame=[replace(self.frame,target=36,received=100,water=37.5,
                               heating=False,thermal_supported=True,pump1="Off",pump2="Off")]
                program=[TargetProgram("climate.hot_tub",100,35.5,38.5,"planned_preheat",1,2,"session")]
                entered,release=asyncio.Event(),asyncio.Event()
                post_intent=[None]
                async def frames():
                    if post_intent[0] is not None:
                        post_intent[0]+=1
                        # The first post-intent read is the actuator's check;
                        # the second is the transport's final awaited packet.
                        if post_intent[0]==2:
                            entered.set()
                            await release.wait()
                    return replace(frame[0],received=clock[0])
                async def service(domain,action,data,**kwargs):
                    clock[0]+=.01
                    frame[0]=replace(frame[0],sequence=frame[0].sequence+1,
                                     received=clock[0],target=data["temperature"])
                self.hass.services.async_call=AsyncMock(side_effect=service)
                transport=self.create_transport(self.hass,"climate.hot_tub",frames,
                    lambda:clock[0],write_guard=lambda:runtime.transmission_current())
                journal=SimpleNamespace(pending=AsyncMock(return_value=False),
                    begin=AsyncMock(),complete=AsyncMock())
                async def evidence(actor):
                    return Evidence(actor=="admin",True,True,True,True,True)
                async def gate_evidence(actor):
                    return GateEvidence(actor=="admin",True,True,True,True,"climate.hot_tub")
                gate=CommissioningGate(SimpleNamespace(async_save=AsyncMock()),
                    "climate.hot_tub",lambda:clock[0],gate_evidence)
                async def read_program():
                    return program[0]
                runtime=ControllerRuntime(transport,journal,gate,evidence,lambda:clock[0],
                    program_reader=read_program,program_current=lambda p:p==program[0],
                    automatic_current=lambda actor,source:current_authority[0] and
                        actor=="admin" and source==transport.source_identity)
                permit=await runtime.prepare("admin",35.5)
                self.assertEqual((await runtime.execute("admin",permit.token)).status,"acknowledged")
                self.assertTrue(await runtime.arm_automatic("admin"))
                self.hass.services.async_call.reset_mock()
                journal.complete.reset_mock()
                async def begin(*args):
                    post_intent[0]=0
                journal.begin.side_effect=begin
                running=asyncio.create_task(runtime.run_automatic())
                try:
                    await asyncio.wait_for(entered.wait(),2)
                    if change=="session_revision":
                        program[0]=replace(program[0],session_revision=3)
                    elif change=="inhibited":
                        program[0]=None
                    elif change=="authority_withdrawn":
                        current_authority[0]=False
                    else:
                        clock[0]=146
                finally:
                    release.set()
                result=await running
                self.assertEqual(result.status,"pre_transmission_rejected")
                self.hass.services.async_call.assert_not_awaited()
                self.assertEqual(journal.complete.await_args.args[1],"not_sent")
                self.assertIsNone(runtime.automatic_baseline)
                self.assertIsNone(gate.actor)

    def test_invalid_registry_source_or_units_never_reach_transport(self):
        for obj, key, invalid in ((self.entity, "unique_id", None),
                                  (self.entity, "platform", "template"),
                                  (self.hass.config.units, "temperature_unit", "°F")):
            with self.subTest(key=key), patch.object(obj, key, invalid), self.assertRaises(ValueError):
                self.transport()
        with self.assertRaises(ValueError):
            self.create_transport(self.hass, "sensor.hot_tub", self.frames, lambda: 100)
        self.hass.services.async_call.assert_not_awaited()
