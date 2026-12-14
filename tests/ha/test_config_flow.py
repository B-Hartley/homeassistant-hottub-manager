"""Exercise setup, options and error recovery through Home Assistant."""

import asyncio
from datetime import timedelta

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hottub_manager import DOMAIN
from custom_components.hottub_manager.session_state import Booking, State


async def start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


@pytest.mark.parametrize(
    ("values", "error"),
    [
        ({"thermostat": "climate.missing"}, {"thermostat": "unavailable"}),
        ({"thermostat": "climate.fahrenheit"}, {"thermostat": "celsius_required"}),
        ({"thermostat": "climate.other"}, {"thermostat": "invalid_thermostat"}),
        ({"outside": "sensor.invalid"}, {"outside": "invalid_outside"}),
        ({"normal_target": 38.25}, {"base": "invalid_temperature"}),
    ],
)
async def test_user_recovery(hass, spa, values, error):
    hass.states.async_set("climate.fahrenheit", "heat", {"temperature_unit": "°F"})
    hass.states.async_set("climate.other", "heat")
    hass.states.async_set("sensor.invalid", "nan", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.outside", "5.0", {"unit_of_measurement": "°C"})
    form = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"thermostat": spa.entity_id, **values}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == error
    assert not hass.config_entries.async_entries(DOMAIN)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"thermostat": spa.entity_id, "outside": "sensor.outside"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == spa.id
    assert dict(entry.data) == {"thermostat": spa.entity_id}
    assert entry.options["outside"] == "sensor.outside"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("legacy", [False, True])
async def test_duplicate(hass, spa, legacy):
    existing = MockConfigEntry(
        domain=DOMAIN,
        unique_id=spa.entity_id if legacy else spa.id,
        data={"thermostat": spa.entity_id},
    )
    existing.add_to_hass(hass)
    form = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"thermostat": spa.entity_id}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("values", "error"),
    [
        ({"thermostat": "climate.missing"}, {"thermostat": "unavailable"}),
        ({"thermostat": "climate.fahrenheit"}, {"thermostat": "celsius_required"}),
        ({"thermostat": "climate.other"}, {"thermostat": "different_spa"}),
        ({"outside": "sensor.invalid"}, {"outside": "invalid_outside"}),
        ({"normal_target": 37.1}, {"base": "invalid_preferences"}),
        ({"normal_target": 39, "finish_threshold": 39}, {"base": "invalid_preferences"}),
        (
            {"legacy_target_entity": "sensor.invalid"},
            {"legacy_target_entity": "invalid_legacy_target"},
        ),
        (
            {"commissioning_writers": ["script.missing"]},
            {"commissioning_writers": "invalid_inventory"},
        ),
        (
            {"automatic_acceptance_enabled": True},
            {"automatic_acceptance_enabled": "automatic_requires_review"},
        ),
        (
            {"lighting_writers": ["automation.missing"]},
            {"lighting_writers": "invalid_lighting_inventory"},
        ),
        (
            {
                "lighting_writers": ["automation.lights"],
                "lighting_inventory_reviewed": True,
                "lighting_test_enabled": True,
            },
            {"lighting_writers": "invalid_lighting_inventory"},
        ),
        (
            {"verified_lid_source": "sensor.fake", "lid": "sensor.lid"},
            {"base": "invalid_frame_evidence"},
        ),
        ({"telegram_planner_enabled": True}, {"base": "invalid_telegram"}),
        ({"telegram_source": "event.missing"}, {"base": "invalid_telegram"}),
        ({"maintenance_water_source": "input_button.missing"}, {"base": "invalid_maintenance"}),
        (
            {
                "maintenance_water_source": "input_button.log",
                "maintenance_filter_source": "input_button.log",
            },
            {"base": "invalid_maintenance"},
        ),
    ],
)
async def test_options_recovery(hass, manager, values, error):
    hass.states.async_set("climate.fahrenheit", "heat", {"temperature_unit": "°F"})
    hass.states.async_set("climate.other", "heat")
    hass.states.async_set("automation.lights", "off")
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(form["flow_id"], values)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == error
    assert manager.options["normal_target"] == 38
    assert not manager.options.get("supervised_test_enabled")
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"normal_target": 38.5}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert manager.state is config_entries.ConfigEntryState.LOADED
    assert manager.options["normal_target"] == 38.5
    assert manager.options["schedule"]["week"][0]["target"] == 38
    assert manager.options["automatic_acceptance_enabled"] is False


async def test_optional_bindings_and_clear(hass, manager):
    registry = er.async_get(hass)
    evidence = registry.async_get_or_create("sensor", "mqtt", "verified")
    bot = registry.async_get_or_create("event", "telegram_bot", "messages")
    hass.states.async_set("automation.lights", "off")
    hass.states.async_set("sensor.outside", "10", {"unit_of_measurement": "°C"})
    hass.states.async_set("input_button.log", "unknown")
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            "outside": "sensor.outside",
            "verified_lid_source": evidence.entity_id,
            "lid": "sensor.lid",
            "telegram_source": bot.entity_id,
            "telegram_allowed_pairs": "1:2",
            "lights": "light.tub",
            "lighting_writers": ["automation.lights"],
            "lighting_inventory_reviewed": True,
            "lighting_test_enabled": True,
            "maintenance_water_source": "input_button.log",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert manager.options["activity_evidence_bindings"] == {"lid": evidence.entity_id}
    assert manager.options["maintenance_sources"] == {"water": "input_button.log"}
    assert manager.options["lighting_test_enabled"] is True
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert manager.options["outside"] is None
    assert manager.options["telegram_source"] is None
    assert manager.options["telegram_allowed_pairs"] == ""
    assert not manager.options["activity_evidence_bindings"]
    assert not manager.options["maintenance_sources"]
    assert manager.options["lighting_test_enabled"] is False
    assert manager.options["lighting_inventory_reviewed"] is False


async def test_existing_booking_guards_threshold(hass, manager):
    start = (dt_util.now() + timedelta(days=1)).replace(hour=13, minute=0).timestamp()
    manager.runtime_data.session_store.state = State(
        bookings=(Booking("once:manual", start, start + 600, 36),)
    )
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"finish_threshold": 37}
    )
    assert result["errors"] == {"base": "invalid_preferences"}
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"finish_threshold": 36}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_repair_invalid_maintenance_options(hass, manager):
    # Simulate an older invalid value on disk, then reopen the editor.
    hass.config_entries.async_update_entry(
        manager, options={**manager.options, "maintenance_intervals": {"water": -1}}
    )
    await hass.async_block_till_done()
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert manager.options["maintenance_intervals"]["water"] == 0


async def test_options_during_unload(hass, manager):
    form = await hass.config_entries.options.async_init(manager.entry_id)
    observer = manager.runtime_data
    async with observer.mutation_lock:
        task = hass.async_create_task(
            hass.config_entries.options.async_configure(form["flow_id"], {})
        )
        await asyncio.sleep(0)
        observer.begin_shutdown()
    assert (await task)["reason"] == "not_loaded"
    assert await hass.config_entries.async_unload(manager.entry_id)
    result = await hass.config_entries.options.async_init(manager.entry_id)
    assert result["reason"] == "not_loaded"


async def test_options_follow_same_registry_identity(hass, manager, spa):
    renamed = er.async_get(hass).async_update_entity(spa.entity_id, new_entity_id="climate.renamed")
    hass.states.async_set(renamed.entity_id, "heat", {"temperature": 37})
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"thermostat": renamed.entity_id}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert manager.state is config_entries.ConfigEntryState.LOADED
    assert manager.unique_id == spa.id
    assert manager.runtime_data.controller_owner.source_current()


async def test_form_translations_match_fields(hass, manager):
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "custom_components" / DOMAIN
    strings = json.loads(await hass.async_add_executor_job((root / "strings.json").read_text))
    english = json.loads(
        await hass.async_add_executor_job((root / "translations/en.json").read_text)
    )
    assert strings == english
    for flow, step, form in (
        ("config", "user", await start(hass)),
        ("options", "init", await hass.config_entries.options.async_init(manager.entry_id)),
    ):
        translations = strings[flow]["step"][step]
        assert (
            set(form["data_schema"].schema)
            == translations["data"].keys()
            == translations["data_description"].keys()
        )
