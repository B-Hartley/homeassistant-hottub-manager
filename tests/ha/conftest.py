"""Fixtures for integration tests using Home Assistant's actual registries."""

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.hottub_manager import DOMAIN


@pytest.fixture(autouse=True)
def enable_manager(enable_custom_integrations):
    """Make the repository's custom component available to the loader."""


@pytest.fixture
def spa(hass):
    """Register a climate source without a network client or any physical services."""
    entity = er.async_get(hass).async_get_or_create(
        "climate", "spaclient", "tub", suggested_object_id="spa"
    )
    hass.states.async_set(entity.entity_id, "heat", {"temperature": 38, "current_temperature": 36})
    return entity


@pytest.fixture
async def manager(hass, spa):
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"thermostat": spa.entity_id}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == spa.id
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED
    yield entry
    if entry.state is config_entries.ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(entry.entry_id)
