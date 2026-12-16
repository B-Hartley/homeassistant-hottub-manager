"""Exercise startup, reload, entity identity and service authorization in HA."""

from unittest.mock import patch

import probatio
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.setup import async_setup_component

from custom_components.hottub_manager import DOMAIN
from custom_components.hottub_manager.sensor import SENSORS


async def call(hass, user, action, **data):
    return await hass.services.async_call(
        DOMAIN, action, data, context=Context(user_id=user.id), blocking=True, return_response=True
    )


async def test_legacy_entry_loads_without_migration(hass, spa):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    legacy = MockConfigEntry(
        domain=DOMAIN,
        unique_id=spa.id,
        title="Hot Tub Manager",
        data={
            "thermostat": spa.entity_id,
            "outside": None,
            "normal_target": 38.5,
            "finish_threshold": 35.5,
            "net_rate": 1.7,
            "learn_from_mode": False,
        },
    )
    legacy.add_to_hass(hass)
    assert await hass.config_entries.async_setup(legacy.entry_id)
    assert legacy.runtime_data.settings["week"][0]["target"] == 38.5
    assert await hass.config_entries.async_unload(legacy.entry_id)


async def test_action_descriptions_before_entries(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    actions = (await async_get_all_descriptions(hass))[DOMAIN]
    assert set(actions) == {
        "automatic_control",
        "supervised_test",
        "lighting_test",
        "maintenance_command",
        "planner_snapshot",
        "session_command",
        "schedule_edit",
        "history_import",
    }
    for name, details in actions.items():
        assert details["description"]
        assert set(details["fields"]) == set(
            hass.services.async_services()[DOMAIN][name].schema.schema
        )


async def test_entities_and_reload(hass, manager):
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, manager.entry_id)
    ids = {entity.unique_id: entity.entity_id for entity in entries}
    assert set(ids) == {f"{manager.entry_id}_{key}" for key, *_ in SENSORS} | {
        f"{manager.entry_id}_control_health"
    }
    assert len(entries) == len(SENSORS) + 1
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, manager.entry_id), manager.entry_id
    )
    assert device is not None
    assert all(e.has_entity_name and e.device_id == device.id for e in entries)
    assert hass.states.get(ids[f"{manager.entry_id}_water"]).state == "36.0"
    assert hass.states.get(ids[f"{manager.entry_id}_control_health"]).state == "observation_only"
    old = manager.runtime_data
    assert await hass.config_entries.async_reload(manager.entry_id)
    await hass.async_block_till_done()
    assert old.closed and old.controller_owner.closed
    assert old._passive_unsubscribe is None
    assert not list(old.async_contexts())
    assert manager.runtime_data is not old
    assert ids == {
        e.unique_id: e.entity_id
        for e in er.async_entries_for_config_entry(registry, manager.entry_id)
    }


async def test_cooling_prediction_is_separate_from_measurement(hass, manager):
    registry = er.async_get(hass)
    prediction = registry.async_get_entity_id("sensor", DOMAIN, f"{manager.entry_id}_estimated_water")
    water = registry.async_get_entity_id("sensor", DOMAIN, f"{manager.entry_id}_water")
    observer = manager.runtime_data
    assert hass.states.get(prediction).state == "unknown"
    observer.async_set_updated_data({**observer.data, "estimated_water": 38.1})
    estimate = hass.states.get(prediction)
    assert float(estimate.state) == 38.1
    assert estimate.attributes["device_class"] == "temperature"
    assert estimate.attributes["unit_of_measurement"] == "°C"
    assert "state_class" not in estimate.attributes
    assert hass.states.get(water).state == "36.0"
    observer.async_set_updated_data({**observer.data, "estimated_water": None})
    assert hass.states.get(prediction).state == "unknown"


async def test_temporary_startup_failure(hass, spa, manager):
    hass.states.async_set(spa.entity_id, "unavailable")
    await hass.config_entries.async_reload(manager.entry_id)
    assert manager.state is ConfigEntryState.SETUP_RETRY
    assert not getattr(manager, "runtime_data", None)
    hass.states.async_set(spa.entity_id, "heat", {"temperature": 38})
    assert await hass.config_entries.async_reload(manager.entry_id)
    assert manager.state is ConfigEntryState.LOADED


async def test_wrong_units(hass, spa, manager):
    hass.states.async_set(spa.entity_id, "heat", {"temperature_unit": "°F"})
    await hass.config_entries.async_reload(manager.entry_id)
    assert manager.state is ConfigEntryState.SETUP_ERROR
    assert not getattr(manager, "runtime_data", None)


async def test_registry_rename(hass, spa, manager):
    renamed = er.async_get(hass).async_update_entity(spa.entity_id, new_entity_id="climate.renamed")
    hass.states.async_set(renamed.entity_id, "heat", {"temperature": 37})
    assert await hass.config_entries.async_reload(manager.entry_id)
    assert manager.unique_id == spa.id
    assert manager.options["thermostat"] == renamed.entity_id
    assert manager.runtime_data.controller_owner.source_current()


async def test_same_name_different_source(hass, spa, manager):
    registry = er.async_get(hass)
    owner = manager.runtime_data.controller_owner
    assert owner.source_current()
    registry.async_remove(spa.entity_id)
    hass.states.async_remove(spa.entity_id)
    replacement = registry.async_get_or_create(
        "climate", "spaclient", "new_spa", suggested_object_id="spa"
    )
    assert replacement.id != manager.unique_id and replacement.entity_id == spa.entity_id
    hass.states.async_set(spa.entity_id, "heat", {"temperature": 39})
    assert not owner.source_current()
    with pytest.raises(ValueError, match="replaced"):
        await owner.initialize()
    await manager.runtime_data.async_refresh()
    assert not manager.runtime_data.last_update_success
    form = await hass.config_entries.options.async_init(manager.entry_id)
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["errors"] == {"thermostat": "different_spa"}
    await hass.config_entries.async_reload(manager.entry_id)
    assert manager.state is ConfigEntryState.SETUP_ERROR
    assert owner.closed


async def test_actions(hass, manager, hass_admin_user, hass_read_only_user):
    with pytest.raises(Unauthorized):
        await call(hass, hass_read_only_user, "planner_snapshot")
    plan = await call(hass, hass_admin_user, "planner_snapshot")
    assert plan["mode"] == "observe_only"
    assert plan["entry_id"] == manager.entry_id
    assert plan["controller"]["physical_commands_enabled"] is False
    for command in ("use_now", "pause"):
        with pytest.raises(Unauthorized):
            await call(
                hass,
                hass_read_only_user,
                "session_command",
                entry_id=manager.entry_id,
                command=command,
                revision=0,
            )

    with pytest.raises(ServiceValidationError, match="confirmation"):
        await call(
            hass, hass_admin_user, "automatic_control", entry_id=manager.entry_id, command="start"
        )
    assert manager.runtime_data.controller_owner.runtime is None
    with pytest.raises(ServiceValidationError, match="disabled"):
        await call(
            hass,
            hass_admin_user,
            "supervised_test",
            entry_id=manager.entry_id,
            command="prepare",
            target=37.5,
        )
    assert manager.runtime_data.controller_owner.runtime is None
    assert (
        await call(
            hass,
            hass_admin_user,
            "session_command",
            entry_id=manager.entry_id,
            command="pause",
            revision=0,
        )
    ) == {"revision": 1}
    with pytest.raises(ServiceValidationError, match="Stale"):
        await call(
            hass,
            hass_admin_user,
            "session_command",
            entry_id=manager.entry_id,
            command="resume",
            revision=0,
        )
    assert manager.runtime_data.session_store.state.paused
    assert (
        await call(
            hass,
            hass_admin_user,
            "schedule_edit",
            entry_id=manager.entry_id,
            scope="week",
            day="0",
            index=0,
            revision=0,
            patch={"target": 37.5},
        )
    ) == {"revision": 1}
    await hass.async_block_till_done()
    assert manager.options["schedule"]["week"][0]["target"] == 37.5
    assert await hass.config_entries.async_unload(manager.entry_id)
    with pytest.raises(ServiceValidationError):
        await call(hass, hass_admin_user, "planner_snapshot")


async def test_invalid_service_fields(hass, manager, hass_admin_user):
    for values in ({"revision": 0.5}, {"revision": False}, {"minutes": 5.25}, {"actor": "other"}):
        with pytest.raises(probatio.Invalid):
            await call(
                hass,
                hass_admin_user,
                "session_command",
                entry_id=manager.entry_id,
                **{"command": "pause", "revision": 0, **values},
            )
    for values in ({"target": 39}, {"minutes": 20}):
        with pytest.raises(ServiceValidationError):
            await call(
                hass,
                hass_admin_user,
                "session_command",
                entry_id=manager.entry_id,
                command="pause",
                revision=0,
                **values,
            )
    assert manager.runtime_data.session_store.state.revision == 0


async def test_storage_error_is_private(hass, manager, hass_admin_user):
    with (
        patch.object(
            manager.runtime_data, "session_command", side_effect=OSError("private-storage-path")
        ),
        pytest.raises(HomeAssistantError) as failure,
    ):
        await call(
            hass,
            hass_admin_user,
            "session_command",
            entry_id=manager.entry_id,
            command="pause",
            revision=0,
        )
    assert "private-storage-path" not in str(failure.value)


async def test_source_outage_recovers_without_rearming(hass, manager, spa, caplog):
    caplog.set_level("INFO", logger="custom_components.hottub_manager.coordinator")
    registry = er.async_get(hass)
    water = registry.async_get_entity_id("sensor", DOMAIN, f"{manager.entry_id}_water")
    observer = manager.runtime_data
    owner = observer.controller_owner
    hass.states.async_set(spa.entity_id, "unavailable")
    await observer.async_refresh()
    await observer.async_refresh()
    assert caplog.text.count("Error fetching Hot Tub Manager data") == 1
    assert hass.states.get(water).state == "unavailable"
    assert not owner.source_current()
    assert observer.target_program is None
    hass.states.async_set(
        spa.entity_id, "heat", {"temperature": 38, "current_temperature": 37}
    )
    await observer.async_refresh()
    assert hass.states.get(water).state == "37.0"
    await observer.async_refresh()
    assert caplog.text.count("Fetching Hot Tub Manager data recovered") == 1
    assert owner.source_current()
    assert owner.runtime is None and owner.automatic_task is None


async def test_cancel_during_source_outage(hass, manager, spa, hass_admin_user):
    hass.states.async_set(spa.entity_id, "unavailable")
    result = await call(
        hass, hass_admin_user, "automatic_control", entry_id=manager.entry_id, command="cancel"
    )
    assert result["status"] == "cancelled"
    assert manager.runtime_data.controller_owner.runtime is None


async def test_action_boundaries(hass, manager, hass_admin_user):
    async def invoke(action, **fields):
        return await call(
            hass, hass_admin_user, action, entry_id=manager.entry_id, **fields
        )

    with pytest.raises(ServiceValidationError, match="not loaded"):
        await call(hass, hass_admin_user, "planner_snapshot", entry_id="missing")
    with pytest.raises(ServiceValidationError, match="thermal learning"):
        await invoke("history_import", dry_run=True)
    with pytest.raises(ServiceValidationError, match="not enabled"):
        await invoke(
            "maintenance_command",
            command="record",
            revision=0,
            confirm=True,
            kind="filter",
        )
    with pytest.raises(ServiceValidationError, match="Stale schedule"):
        await invoke(
            "schedule_edit", scope="week", day=0, index=0, revision=1, patch={}
        )

    observer = manager.runtime_data
    with patch.object(observer, "maintenance_snapshot", side_effect=OSError("private")):
        snapshot = await invoke("planner_snapshot")
        assert snapshot["maintenance"] == {
            "status": "unavailable",
            "logging_enabled": False,
        }
    with (
        patch.object(observer, "controller_owner", None),
        pytest.raises(HomeAssistantError, match="Controller unavailable"),
    ):
        await invoke("automatic_control", command="status")
    with patch.object(
        observer, "session_command", side_effect=PermissionError("private")
    ), pytest.raises(Unauthorized):
        await invoke("session_command", command="pause", revision=0)
    for command, fields, reason in (
        ("pause", {"booking_id": "bogus"}, "Unexpected booking identity"),
        ("pause", {"local_start": "10:00"}, "Unexpected booking time"),
        ("ready_by", {}, "Provide a local time"),
        ("edit_booking", {"booking_id": "x", "schedule_revision": 0}, "Edit requires"),
        ("use_now", {"target": 28}, "outside configured"),
    ):
        with pytest.raises(ServiceValidationError, match=reason):
            await invoke("session_command", command=command, revision=0, **fields)
    assert observer.session_store.state.revision == 0
