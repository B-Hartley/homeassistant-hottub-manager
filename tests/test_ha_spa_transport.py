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
