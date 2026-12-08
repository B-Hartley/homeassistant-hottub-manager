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
        self.frame=Frame(1,99,36,26.5,40,True,"Celsius","High")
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

    def transport(self):
        return self.create_transport(self.hass,"climate.hot_tub",self.frames,lambda:100)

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
