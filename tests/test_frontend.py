"""Frontend registration tests with isolated Home Assistant API doubles."""
import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


class FrontendTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        names = ["homeassistant", "homeassistant.components",
                 "homeassistant.components.http", "homeassistant.components.frontend",
                 "homeassistant.components.lovelace", "homeassistant.components.lovelace.const",
                 "homeassistant.components.lovelace.dashboard", "homeassistant.const",
                 "homeassistant.core"]
        modules = {name: ModuleType(name) for name in names}
        for name, mod in modules.items():
            parent, _, child = name.rpartition(".")
            if parent:
                setattr(modules[parent], child, mod)
        modules[names[2]].StaticPathConfig = Mock()
        self.panel = modules[names[3]]
        self.panel.async_panel_exists = Mock(return_value=False)
        self.panel.async_register_built_in_panel = Mock()
        modules[names[5]].LOVELACE_DATA = "lovelace"
        modules[names[6]].LovelaceYAML = Mock()
        modules[names[7]].EVENT_HOMEASSISTANT_STARTED = "started"
        modules[names[8]].CoreState = SimpleNamespace(running="running")
        name = "custom_components.hottub_manager.frontend"
        with patch.dict(sys.modules, modules):
            spec = importlib.util.find_spec(name)
            self.frontend = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.frontend)

    async def test_migrate_and_deduplicate(self):
        f = self.frontend
        items = [{"id": "old", "url": f.LEGACY_PATH+"?v=1", "type": "module"},
                 {"id": "duplicate", "url": f.CARD_PATH, "type": "module"},
                 {"id": "other", "url": "/local/other.js", "type": "module"}]
        resources = SimpleNamespace(loaded=True, async_items=lambda: items,
            async_update_item=AsyncMock(), async_delete_item=AsyncMock(),
            async_create_item=AsyncMock())
        await f.async_register_resource(resources)
        resources.async_update_item.assert_awaited_once_with(
            "old", {"url": f.CARD_PATH+"?v="+f.VERSION, "res_type": "module"})
        resources.async_delete_item.assert_awaited_once_with("duplicate")
        resources.async_create_item.assert_not_awaited()

    async def test_current_resource_unchanged(self):
        f = self.frontend
        resources = SimpleNamespace(loaded=True,
            async_items=lambda: [{"id":"current", "url":f.CARD_PATH+"?v="+f.VERSION, "type":"module"}],
            async_update_item=AsyncMock(), async_delete_item=AsyncMock(),
            async_create_item=AsyncMock())
        await f.async_register_resource(resources)
        resources.async_update_item.assert_not_awaited()
        resources.async_delete_item.assert_not_awaited()
        resources.async_create_item.assert_not_awaited()

    def test_dashboard_preserved_and_idempotent(self):
        f = self.frontend
        existing = object()
        lovelace = SimpleNamespace(dashboards={f.DASHBOARD_PATH: existing})
        f.register_dashboard(None, lovelace)
        self.assertIs(lovelace.dashboards[f.DASHBOARD_PATH], existing)
        self.panel.async_register_built_in_panel.assert_not_called()
        lovelace.dashboards.clear()
        f.register_dashboard(None, lovelace)
        f.register_dashboard(None, lovelace)
        self.panel.async_register_built_in_panel.assert_called_once()
