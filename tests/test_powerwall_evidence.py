import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from custom_components.hottub_manager.powerwall_evidence import PowerwallEvidence

class PowerwallTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.connected=object()
        self.api=SimpleNamespace(get_grid_status=AsyncMock(return_value=self.connected))
        self.coordinator=SimpleNamespace(last_update_success=True)
        self.source=(object(),self.api,self.coordinator)
        self.states={"grid":SimpleNamespace(state="on")}
        self.adapter=PowerwallEvidence(lambda _:self.source,self.connected,lambda:100)
    async def test_connected(self):
        result=await self.adapter.read("grid",self.states)
        self.assertEqual(result["status"],"fresh")
        self.api.get_grid_status.assert_awaited_once()
    async def test_disconnected_or_disagreement(self):
        self.api.get_grid_status.return_value=object()
        self.assertIsNone(await self.adapter.read("grid",self.states))
        self.api.get_grid_status.return_value=self.connected
        self.states["grid"].state="off"
        self.assertIsNone(await self.adapter.read("grid",self.states))
    async def test_failed_poll(self):
        self.api.get_grid_status.side_effect=OSError()
        self.assertIsNone(await self.adapter.read("grid",self.states))
    async def test_reloaded_source(self):
        async def read():
            self.source=(object(),self.api,self.coordinator)
            return self.connected
        self.api.get_grid_status.side_effect=read
        self.assertIsNone(await self.adapter.read("grid",self.states))
    async def test_failed_coordinator(self):
        self.coordinator.last_update_success=False
        self.assertIsNone(await self.adapter.read("grid",self.states))
        self.api.get_grid_status.assert_not_awaited()
