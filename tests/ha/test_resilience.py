"""Failures and recovery at HA boundaries, without access to real equipment."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import async_update_entity

from custom_components.hottub_manager import DOMAIN
from custom_components.hottub_manager.learning import Episode
from custom_components.hottub_manager.usage_history import Usage


async def test_health_outage_is_private_and_independent(hass, manager, caplog):
    registry = er.async_get(hass)
    health = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{manager.entry_id}_control_health"
    )
    water = registry.async_get_entity_id("sensor", DOMAIN, f"{manager.entry_id}_water")
    caplog.set_level("INFO", logger="custom_components.hottub_manager.sensor")
    owner = manager.runtime_data.controller_owner
    with patch.object(owner, "status", side_effect=[OSError("private detail"), None]):
        for _ in range(2):
            await async_update_entity(hass, health)
            assert hass.states.get(health).state == "unavailable"
            assert hass.states.get(water).state == "36.0"
    for _ in range(2):
        await async_update_entity(hass, health)
        assert hass.states.get(health).state == "observation_only"
    assert caplog.text.count("control health unavailable") == 1
    assert caplog.text.count("control health recovered") == 1
    assert "private detail" not in caplog.text
    assert owner.runtime is None


async def test_handover_notifications_do_not_change_health(hass, manager):
    health = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{manager.entry_id}_control_health"
    )
    prefix = "custom_components.hottub_manager.sensor.HandoverMonitor"
    with (
        patch(f"{prefix}.update", side_effect=["no_owner", "no_owner", "clear"]),
        patch(f"{prefix}.delivered_action") as delivered,
        patch.object(
            type(hass.services), "async_call", side_effect=[OSError(), None, None]
        ) as service,
    ):
        for _ in range(3):
            await async_update_entity(hass, health)
            assert hass.states.get(health).state == "observation_only"
        assert [call.args[1] for call in service.await_args_list] == [
            "create",
            "create",
            "dismiss",
        ]
        assert [call.args[0] for call in delivered.call_args_list] == [
            "no_owner",
            "clear",
        ]


async def test_history_and_short_edges_survive_poll_boundaries(hass, manager):
    observer = manager.runtime_data
    record = Usage(100, 300, "auto", False)
    await observer.usage_store.add(record)
    await observer.usage_store.add(record)
    episode = Episode(34, 36, 10, 1, True, "closed")
    await observer.calibration.add(episode)
    door, lid = "binary_sensor.door", "sensor.lid"
    hass.states.async_set(door, "off")
    hass.states.async_set(lid, "closed")
    hass.states.async_set("sensor.legacy", "37")
    hass.config_entries.async_update_entry(
        manager,
        options={
            **manager.options,
            "activity_bindings": {"conservatory_door": door, "lid": lid},
            "legacy_target_entity": "sensor.legacy",
            "control_strategy": "native",
        },
    )
    await hass.async_block_till_done()
    current = manager.runtime_data
    assert current is not observer
    assert current.calibration.episodes == [episode]
    assert current.usage_store.records == [record]
    assert current.legacy_audit is not None
    tracker = current.door_lid_usage
    hass.states.async_set(door, "on")
    hass.states.async_set(door, "off")
    hass.states.async_set(lid, "open")
    await hass.async_block_till_done()
    assert tracker.entry_candidate
    assert await hass.config_entries.async_unload(manager.entry_id)
    hass.states.async_set(lid, "closed")
    await hass.async_block_till_done()
    assert tracker.raw == "open"


async def test_powerwall_requires_matching_live_gateway(hass, manager, monkeypatch):
    import sys
    from unittest.mock import Mock

    from homeassistant.config_entries import ConfigEntryState

    connected = object()
    monkeypatch.setitem(
        sys.modules,
        "tesla_powerwall",
        SimpleNamespace(GridStatus=SimpleNamespace(CONNECTED=connected)),
    )
    source = "binary_sensor.grid"
    hass.states.async_set(source, "on")
    owner = manager.runtime_data.controller_owner
    config = {"outage_inverted": True, "outage_entity": source}
    api = SimpleNamespace(get_grid_status=AsyncMock(return_value=connected))
    data = {
        "api_changed": False,
        "base_info": SimpleNamespace(gateway_din="home"),
        "api_instance": api,
        "coordinator": SimpleNamespace(last_update_success=True),
    }
    entry = SimpleNamespace(
        domain="powerwall", state=ConfigEntryState.LOADED, runtime_data=data
    )
    entity = SimpleNamespace(
        platform="powerwall", config_entry_id="one", unique_id="home_grid_status"
    )
    registry = Mock()
    registry.async_get.return_value = entity
    with (
        patch.object(owner, "entry", SimpleNamespace(options=config)),
        patch.object(er, "async_get", return_value=registry),
        patch.object(type(hass.config_entries), "async_get_entry", return_value=entry),
    ):
        assert (await owner._grid_sample())["status"] == "fresh"
        for field, invalid in [
            ("api_changed", True),
            ("base_info", None),
            ("api_instance", None),
            ("coordinator", None),
        ]:
            with patch.dict(data, {field: invalid}):
                assert await owner._grid_sample() is None
        for obj, field, value in [
            (entry, "state", ConfigEntryState.NOT_LOADED),
            (entity, "platform", "template"),
            (entity, "unique_id", "other_grid_status"),
        ]:
            with patch.object(obj, field, value):
                assert await owner._grid_sample() is None
        with patch.dict(config, outage_entity="sensor.grid"):
            assert await owner._grid_sample() is None
        api.get_grid_status.assert_awaited_once()
        with patch.object(owner.powerwall_evidence, "read", side_effect=OSError()):
            assert await owner._grid_sample() is None


async def test_invalid_stored_preferences_do_not_load(hass, spa):
    from homeassistant.config_entries import ConfigEntryState
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    for identity, source, target in [
        (None, spa.entity_id, 38),
        (spa.id, spa.entity_id, 99),
        ("missing-id", "sensor.fake", 38),
    ]:
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=identity,
            data={
                "thermostat": source,
                "normal_target": target,
                "finish_threshold": 35.5,
                "outside": None,
                "net_rate": 1.7,
                "learn_from_mode": False,
            },
        )
        entry.add_to_hass(hass)
        assert not await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_ERROR
        await hass.config_entries.async_remove(entry.entry_id)


async def test_optional_bot_failure_preserves_observation(hass, manager):
    with patch(
        "custom_components.hottub_manager.ha_telegram.TelegramPlanner",
        side_effect=ValueError(),
    ):
        hass.config_entries.async_update_entry(
            manager,
            options={
                **manager.options,
                "telegram_planner_enabled": True,
            },
        )
        await hass.async_block_till_done()
    assert manager.runtime_data.telegram_setup_status == "adapter_unavailable"
    assert manager.runtime_data.data["water"] == 36


async def test_recovery_routes_are_admin_only(
    hass, manager, hass_admin_user, hass_read_only_user
):
    import pytest

    owner = manager.runtime_data.controller_owner
    actor = hass_admin_user.id
    for action in (owner.lighting_action, owner.supervised_action):
        for command in ("cancel", "inspect_recovery", "review_recovery"):
            with pytest.raises(PermissionError):
                await action(hass_read_only_user.id, command)
        with pytest.raises(ValueError, match="Unknown"):
            await action(actor, "invalid")
    assert owner.runtime is None
    light = AsyncMock()
    with patch.object(owner, "light_owner", light):
        await owner.lighting_action(actor, "inspect_recovery")
        light.recovery.assert_awaited_once_with(actor)
        await owner.lighting_action(
            actor, "review_recovery", event="test", observed=False
        )
        light.recovery.assert_awaited_with(
            actor, event="test", observed=False, review=True
        )
        await owner.lighting_action(actor, "execute", token="expired")
        light.execute.assert_awaited_once_with(actor, "expired")
        with patch.object(owner, "_automatic_running", return_value=True):
            with pytest.raises(RuntimeError, match="Stop automatic"):
                await owner.lighting_action(actor, "execute", token="ignored")
            light.execute.assert_awaited_once()
    runtime = AsyncMock()
    result = SimpleNamespace(status="no_pending_operation", operation=None)
    runtime.inspect_recovery.return_value = result

    async def review(operation, target, identity, authorize):
        assert (operation, target, identity) == ("test", 36, actor)
        assert await authorize(identity)
        assert not await authorize(hass_read_only_user.id)
        return result

    runtime.review_recovery.side_effect = review
    with patch.object(owner, "initialize", return_value=runtime):
        for command in ("inspect_recovery", "review_recovery"):
            assert await owner.supervised_action(
                actor, command, operation="test", target=36
            ) == {"status": "no_pending_operation", "operation": None}
    runtime.execute.assert_not_awaited()


async def test_shutdown_during_diagnostics_blocks_all_previews(
    hass, manager, hass_admin_user, hass_read_only_user
):
    from homeassistant.util import dt as dt_util

    owner = manager.runtime_data.controller_owner
    report = await owner.diagnostics(hass_read_only_user.id, dt_util.now)
    assert not report["physical_commands_enabled"]
    assert "administrator" in report["checks"]

    async def retire():
        owner.closed = True
        raise OSError()

    with patch.object(owner, "diagnostic_frames", retire):
        report = await owner.diagnostics(hass_admin_user.id, dt_util.now)
    assert not report["all_checks_clear"]
    for key in ("test_preview", "local_test_preview", "measurement_probe_preview"):
        assert not report[key]["enabled"]
    assert (await owner.lighting_status(dt_util.now))["state"] == "unavailable"
    assert owner.runtime is None


async def test_retiring_owner_cannot_report_healthy(hass, manager):
    health = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{manager.entry_id}_control_health"
    )
    observer = manager.runtime_data
    with patch.object(observer, "controller_owner", None):
        await async_update_entity(hass, health)
        assert hass.states.get(health).state == "unavailable"

    async def retire():
        observer.closed = True
        return {"state": "disarmed"}

    with (
        patch.object(observer.controller_owner, "status", retire),
        patch.object(observer, "closed", False),
    ):
        await async_update_entity(hass, health)
        assert hass.states.get(health).state == "unavailable"


async def test_reacceptance_cannot_cross_source_or_review_changes(
    hass, manager, hass_admin_user, hass_read_only_user
):
    from unittest.mock import Mock

    import pytest

    from custom_components.hottub_manager.restart_review import review_record

    actor = hass_admin_user.id
    owner = manager.runtime_data.controller_owner
    options = {
        "supervised_test_enabled": True,
        "automatic_acceptance_enabled": True,
        "control_strategy": "optimized",
    }
    entry = SimpleNamespace(data=manager.data, options=options)
    runtime = Mock(
        transport=SimpleNamespace(source_identity="b" * 64), automatic_epoch=None
    )
    runtime.arm_automatic = AsyncMock(return_value=False)
    authority = Mock(review=AsyncMock(return_value=False))
    with (
        patch.object(owner, "entry", entry),
        patch.object(owner, "initialize", return_value=runtime) as initialize,
        patch.object(owner, "restart_review", AsyncMock()) as store,
    ):
        with pytest.raises(PermissionError):
            await owner.start_automatic(hass_read_only_user.id)
        with pytest.raises(ValueError):
            await owner.start_automatic(actor, locally_witnessed=True)
        assert (await owner.start_automatic(actor, resume=True))[
            "status"
        ] == "supervised_test_required"
        options["control_strategy"] = "native"
        store.async_load.side_effect = OSError()
        assert (await owner.start_automatic(actor, resume=True))[
            "status"
        ] == "standby_reacceptance_blocked"
        initialize.assert_not_awaited()
        store.async_load.side_effect = None
        store.async_load.return_value = review_record(
            actor, "a" * 64, entry.data, options
        )
        assert (await owner.start_automatic(actor, resume=True))[
            "status"
        ] == "restart_review_required"
        runtime.prepare_reacceptance.assert_not_called()
        with (
            patch.object(owner, "runtime", runtime),
            patch.object(owner, "automatic_authority", authority),
        ):
            assert (await owner.start_automatic(actor))["status"] == "review_required"
            runtime.arm_automatic.assert_not_awaited()
            authority.review.return_value = True
            assert (await owner.start_automatic(actor))[
                "status"
            ] == "automatic_disarmed"
            runtime.arm_automatic.return_value = True
            authority.current.return_value = False
            assert (await owner.start_automatic(actor))[
                "status"
            ] == "automatic_disarmed"
            store.async_save.assert_not_awaited()
            assert owner.automatic_task is None
            assert authority.revoke.call_count == 3


async def test_mapped_light_requires_real_spa_channel(hass, manager, spa):
    import pytest

    from custom_components.hottub_manager.ha_light_evidence import mapped_light_report
    from custom_components.hottub_manager.ha_light_transport import (
        create_pinned_light_transport,
    )
    from custom_components.hottub_manager.ha_spa_frames import create_frame_provider

    with pytest.raises(ValueError, match="configured spa"):
        create_pinned_light_transport(
            hass, spa.entity_id, "light.missing", lambda: 0, None
        )
    assert await create_frame_provider(hass, "climate.missing")() is None
    with patch.object(er, "async_get", side_effect=RuntimeError()):
        result = mapped_light_report(hass, manager, {})
    assert result["status"] == "source_unverified"
    assert not result["authorization"]
