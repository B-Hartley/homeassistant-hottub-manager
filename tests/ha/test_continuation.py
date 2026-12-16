"""Verify one-use, source-bound native scheduler handover in Home Assistant."""

from time import time
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from test_runtime import call

from custom_components.hottub_manager.continuation import (
    MAX_RESTART_SECONDS,
    Continuation,
    _store,
    close_for_restart,
    setup_continuation,
)
from custom_components.hottub_manager.restart_review import review_record

SOURCE = "a" * 64


@pytest.fixture
async def native(hass, manager):
    hass.config_entries.async_update_entry(
        manager, options={**manager.options, "control_strategy": "native"}
    )
    await hass.async_block_till_done()
    return manager.runtime_data.controller_owner


def active_owner(native, actor="admin"):
    runtime = Mock(automatic_actor=actor, release_claim=None, close=AsyncMock())
    runtime.transport.source_identity = SOURCE
    runtime.supervised.actuator.faulted = False
    native.runtime = runtime
    native.keep_running = True
    native._automatic_running = Mock(return_value=True)
    native.journal = AsyncMock()
    native.journal.pending.return_value = False
    native.journal.acknowledged_record.return_value = {
        "source": SOURCE,
        "target": 28,
        "operation": "standby",
    }
    native.restart_review = AsyncMock()
    native.restart_review.async_load.return_value = review_record(
        actor, SOURCE, native.entry.data, native.entry.options
    )


async def test_clean_reload_consumes_once(hass, manager, native):
    active_owner(native)
    with patch.object(
        type(native), "start_automatic", return_value={"status": "automatic_started"}
    ) as start:
        assert await hass.config_entries.async_reload(manager.entry_id)
        await hass.async_block_till_done()
        start.assert_awaited_once()
        assert start.await_args.args == ("admin",)
        options = start.await_args.kwargs
        assert options["keep_running"] and options["resume"]
        assert "locally_witnessed" not in options
        ticket = options["continuation"]
        receipt = await native.restart_review.async_load()
        assert await ticket.matches(native.journal, receipt)
        native.journal.pending.return_value = True
        assert not await ticket.matches(native.journal, receipt)
        native.journal.pending.return_value = False
        native.journal.acknowledged_record.return_value["operation"] = "replacement"
        assert not await ticket.matches(native.journal, receipt)
        assert await _store(native).async_load() is None
        assert await hass.config_entries.async_reload(manager.entry_id)
        await hass.async_block_till_done()
        start.assert_awaited_once()


@pytest.mark.parametrize("reason", ["cancel", "fault", "pending", "stopped", "changed"])
async def test_no_handover_after_revocation(native, reason):
    active_owner(native)
    if reason == "cancel":
        native.keep_running = False
    elif reason == "fault":
        native.runtime.supervised.actuator.faulted = True
    elif reason == "pending":
        native.journal.pending.return_value = True
    elif reason == "stopped":
        native.runtime.automatic_epoch = None
    else:
        native.restart_review.async_load.return_value["source"] = "b" * 64
    await close_for_restart(native)
    assert native.closed
    assert await _store(native).async_load() is None


@pytest.mark.parametrize("age", [-60, MAX_RESTART_SECONDS + 1, None])
async def test_stale_or_corrupt_handover_is_consumed(hass, manager, native, age):
    await _store(native).async_save(
        {"actor": "admin", "operation": "op", "stopped": time() - age if age else None}
    )
    with patch.object(native, "start_automatic") as start:
        await setup_continuation(hass, manager, native)
        await hass.async_block_till_done()
        start.assert_not_awaited()
        assert await _store(native).async_load() is None


async def test_handover_cannot_be_invoked_with_an_unrelated_ticket(
    native, hass_admin_user
):
    ticket = Continuation(hass_admin_user.id, "op", time())
    result = await native.start_automatic(
        hass_admin_user.id, resume=True, continuation=ticket
    )
    assert result["status"] == "automatic_disarmed"
    assert native.runtime is None


async def test_keep_running_requires_confirmed_resume(
    hass, manager, native, hass_admin_user
):
    values = {"entry_id": manager.entry_id, "keep_running": True}
    with patch.object(
        native, "start_automatic", return_value={"status": "automatic_started"}
    ) as start:
        for command in ("start", "cancel", "status", "resume_local"):
            with pytest.raises(ServiceValidationError):
                await call(
                    hass,
                    hass_admin_user,
                    "automatic_control",
                    command=command,
                    **values,
                )
        start.assert_not_awaited()
        await call(
            hass,
            hass_admin_user,
            "automatic_control",
            command="resume_local",
            confirm=True,
            **values,
        )
        start.assert_awaited_once_with(
            hass_admin_user.id, resume=True, locally_witnessed=True, keep_running=True
        )


@pytest.mark.parametrize(
    "scenario",
    [
        "normal",
        "clear",
        "cancel",
        "open",
        "changed",
        "expired",
        "outage",
        "extension",
        "persistent",
        "stop_wait",
        "wrong_review",
        "no_confirm",
    ],
)
async def test_live_native_handover_rechecks_spa_without_sending_a_test(
    hass, manager, spa, hass_admin_user, scenario
):
    """Reproduce missing timestamps and a manual 26.5 C baseline, then reload."""
    from homeassistant.util import dt as dt_util

    from custom_components.hottub_manager.actuator import Reading

    actor = hass_admin_user.id
    source = "custom_components.hottub_manager.ha_controller.create_transport"
    options = {
        **manager.options,
        "control_strategy": "native",
        "automatic_acceptance_enabled": True,
        "supervised_test_enabled": True,
        "commissioning_inventory_reviewed": True,
        "commissioning_writers": ["automation.other"],
        "outage_entity": "binary_sensor.grid_failure",
        "power_down_entity": "binary_sensor.down",
        "activity_bindings": {"people": "binary_sensor.people", "lid": "sensor.lid"},
    }
    if scenario == "extension":
        from datetime import timedelta

        options["event_feed_entity"] = "sensor.events"
        now = dt_util.now()

        def feed(minutes):
            events = (
                [
                    {
                        "start": now.isoformat(),
                        "end": (now + timedelta(minutes=minutes)).isoformat(),
                        "confirmed": True,
                        "kind": "down",
                    }
                ]
                if minutes
                else []
            )
            hass.states.async_set(
                "sensor.events",
                "ok",
                {
                    "source_updated_at": now.isoformat(),
                    "valid_until": (now + timedelta(hours=3)).isoformat(),
                    "events": events,
                },
            )

        feed(0)
    hass.states.async_set("automation.other", "off", {"current": 0})
    for entity in ("binary_sensor.grid_failure", "binary_sensor.down"):
        hass.states.async_set(
            entity, "off", {"source_updated_at": dt_util.now().isoformat()}
        )
    hass.states.async_set("binary_sensor.people", "off")
    hass.states.async_set("sensor.lid", "closed")
    hass.states.async_set(
        spa.entity_id, "heat", {"temperature": 26.5, "current_temperature": 35}
    )
    transport = AsyncMock()
    transport.source_identity = SOURCE
    transport.read.return_value = Reading(
        26.5, 26.5, 40, 0.5, True, True, True, "Off", "Off", "ready", 35, False, True
    )
    packet = {
        "sequence": 1,
        "received": 0,
        "target": 26.5,
        "minimum": 26.5,
        "maximum": 40,
        "connected": True,
        "scale": "Celsius",
        "range_name": "High",
        "pump1": "Off",
        "pump2": "Off",
        "native_mode": "ready",
        "water": 35,
        "heating": False,
    }
    from time import monotonic

    from custom_components.hottub_manager.spa_frames import decode_frame

    provider = AsyncMock(
        side_effect=lambda: decode_frame(dict(packet, received=monotonic()))
    )
    provider.source_replaced = Mock(return_value=False)
    provider.connection_diagnostics = Mock(return_value={})
    with (
        patch(source, return_value=transport),
        patch(
            "custom_components.hottub_manager.coordinator.create_frame_provider",
            return_value=provider,
        ),
    ):
        hass.config_entries.async_update_entry(manager, options=options)
        await hass.async_block_till_done()
        owner = manager.runtime_data.controller_owner
        await owner.restart_review.async_save(
            review_record(actor, SOURCE, manager.data, options)
        )
        owner.journal.bind_source(SOURCE)
        await owner.journal.begin("standby", 28)
        await owner.journal.complete("standby", "acknowledged")
        values = {"entry_id": manager.entry_id, "keep_running": True, "confirm": True}
        blocked = await call(
            hass, hass_admin_user, "automatic_control", command="resume", **values
        )
        assert blocked["reason"] == "safety_checks: unoccupied, lid_closed"
        if scenario != "normal":

            def down(state):
                hass.states.async_set(
                    "binary_sensor.down",
                    state,
                    {"source_updated_at": dt_util.now().isoformat()},
                )

            async def refresh():
                await manager.runtime_data.async_refresh()
                await hass.async_block_till_done()

            async def cancel():
                await call(
                    hass,
                    hass_admin_user,
                    "automatic_control",
                    command="cancel",
                    entry_id=manager.entry_id,
                )

            if scenario == "extension":
                feed(30)
            else:
                down("on")
            if scenario == "outage":
                hass.states.async_set(
                    "binary_sensor.grid_failure",
                    "on",
                    {"source_updated_at": dt_util.now().isoformat()},
                )
            await refresh()
            if scenario in ("persistent", "stop_wait", "wrong_review", "no_confirm"):

                async def enable():
                    return await call(
                        hass,
                        hass_admin_user,
                        "automatic_control",
                        command="enable",
                        entry_id=manager.entry_id,
                        confirm=scenario != "no_confirm",
                    )

                async def reload_owner():
                    assert await hass.config_entries.async_reload(manager.entry_id)
                    await hass.async_block_till_done()
                    return manager.runtime_data.controller_owner

                if scenario == "no_confirm":
                    with pytest.raises(ServiceValidationError):
                        await enable()
                    return
                if scenario == "wrong_review":
                    await owner.restart_review.async_save(
                        review_record("different", SOURCE, manager.data, options)
                    )
                    assert (await enable())["status"] == "restart_review_required"
                    return
                assert (await enable())["status"] == "schedule_enabled"
                assert (await enable())["status"] == "schedule_enabled"
                assert (await owner.status())["state"] == "schedule_waiting"
                owner = await reload_owner()
                assert (await owner.status())["state"] == "schedule_waiting"
                assert not (await owner.status())["physical_commands_enabled"]
                if scenario == "persistent":
                    hass.states.async_set("sensor.lid", "open")
                    down("off")
                    await refresh()
                    assert not owner._automatic_running()
                    import asyncio
                    from dataclasses import replace

                    applied = asyncio.Event()

                    async def readback(_op, target):
                        packet["target"] = target
                        hass.states.async_set(
                            spa.entity_id,
                            "heat",
                            {"temperature": target, "current_temperature": 35},
                        )
                        transport.read.return_value = replace(
                            transport.read.return_value, target=target
                        )
                        applied.set()
                        return transport.read.return_value

                    transport.wait_readback.side_effect = readback
                    transport.set_temperature.assert_not_called()
                    hass.states.async_set("sensor.lid", "closed")
                    await refresh()
                    await asyncio.wait_for(applied.wait(), 3)
                    transport.set_temperature.assert_awaited_once()
                    assert (
                        transport.set_temperature.await_args.kwargs["expected_before"]
                        == 26.5
                    )
                    assert (await owner.status())["state"] == "automatic_armed"
                    owner = await reload_owner()
                    assert owner._automatic_running(), owner.automatic_outcome
                    assert (await owner.status())["automatic_controller"]["persistent"]
                await cancel()
                down("off")
                await refresh()
                owner = await reload_owner()
                assert not owner._automatic_running()
                assert owner.persistent is None
                assert transport.set_temperature.await_count == int(
                    scenario == "persistent"
                )
                return
            values["wait_for_power_down"] = True
            waiting = await call(
                hass,
                hass_admin_user,
                "automatic_control",
                command="resume_local",
                **values,
            )
            if scenario == "outage":
                assert waiting["status"] == "standby_reacceptance_blocked"
                assert owner.power_down_wait is None
                return
            assert waiting["status"] == "waiting_for_power_down", waiting
            await refresh()
            status = await owner.status()
            assert status["state"] == "waiting_for_power_down", status
            assert not status["physical_commands_enabled"]
            wait = owner.power_down_wait
            if scenario == "extension":
                assert wait.not_before == now.timestamp() + 1800
                feed(60)
                await refresh()
                feed(0)
                await refresh()
                assert wait.not_before == now.timestamp() + 3600
                assert owner.power_down_wait is wait
                assert not owner._automatic_running()
                await cancel()
                transport.set_temperature.assert_not_called()
                return
            if scenario == "cancel":
                await cancel()
            elif scenario == "open":
                hass.states.async_set("sensor.lid", "open")
            elif scenario == "expired":
                wait.started -= 11000
            elif scenario == "changed":
                packet["target"] = 28
                hass.states.async_set(
                    spa.entity_id,
                    "heat",
                    {"temperature": 28, "current_temperature": 35},
                )
            down("off")
            await refresh()
            assert owner.power_down_wait is None, manager.runtime_data.data
            if scenario == "clear":
                assert (await owner.status())["state"] == "automatic_manual_hold", (
                    owner.automatic_outcome
                )
                await cancel()
            else:
                assert not owner._automatic_running()
            transport.set_temperature.assert_not_called()
            return
        started = await call(
            hass, hass_admin_user, "automatic_control", command="resume_local", **values
        )
        assert started["status"] == "automatic_started", started
        assert (await owner.status())["state"] == "automatic_manual_hold"
        assert await hass.config_entries.async_reload(manager.entry_id)
        await hass.async_block_till_done()
        current = manager.runtime_data.controller_owner
        status = await current.status()
        assert status["state"] == "automatic_manual_hold", status[
            "automatic_controller"
        ]
        assert not status["physical_commands_enabled"]
        assert status["automatic_controller"]["keep_running"]
        assert status["last_acknowledged_command"]["target"] == 28
        await call(
            hass,
            hass_admin_user,
            "automatic_control",
            command="cancel",
            entry_id=manager.entry_id,
        )
        assert await hass.config_entries.async_reload(manager.entry_id)
        await hass.async_block_till_done()
        assert manager.runtime_data.controller_owner.runtime is None
        transport.set_temperature.assert_not_called()


@pytest.mark.parametrize("failure", ["blocked", "error", "cancel", "closed"])
async def test_failed_restore_is_not_retried(hass, manager, native, failure):
    ticket = {"actor": "admin", "operation": "standby", "stopped": time()}
    await _store(native).async_save(ticket)
    with patch(
        "custom_components.hottub_manager.continuation.async_at_started"
    ) as ready:
        await setup_continuation(hass, manager, native)
        restore = ready.call_args.args[1]

    async def refresh():
        if failure == "cancel":
            native.continuation = None

    if failure == "closed":
        await native.close()
    with (
        patch.object(manager.runtime_data, "async_refresh", refresh),
        patch.object(native, "start_automatic") as start,
    ):
        start.return_value = {"status": "review_required"}
        if failure == "error":
            start.side_effect = RuntimeError("private")
        await restore(hass)
        await restore(hass)
        if failure in ("closed", "cancel"):
            start.assert_not_awaited()
        else:
            start.assert_awaited_once()
            assert native.automatic_outcome in ("handover_failed", "review_required")
        assert await _store(native).async_load() is None


async def test_failed_save_keeps_owner_closed(native, caplog):
    active_owner(native)
    native.restart_review.async_load.side_effect = OSError("sensitive detail")
    await close_for_restart(native)
    assert native.closed
    assert "sensitive detail" not in caplog.text
    assert "Resume manually" in caplog.text
    assert await _store(native).async_load() is None


async def test_persistent_schedule_rejects_unverified_requests(native, hass_admin_user):
    from custom_components.hottub_manager.persistent_schedule import (
        enable,
        restore_preference,
    )

    actor = hass_admin_user.id
    with pytest.raises(PermissionError):
        await enable(native, "missing")
    assert (await enable(native, actor))["status"] == "automatic_disabled"
    with patch.object(native, "automatic_enabled", return_value=True):
        native.power_down_wait = Mock()
        assert (await enable(native, actor))["status"] == "control_already_requested"
        native.power_down_wait = None
        await native.schedule_store.async_save({"actor": actor})
        assert await restore_preference(native)
        assert native.automatic_outcome == "restart_review_required"
        assert native.persistent is None


@pytest.mark.parametrize("step", ["load", "save"])
async def test_cancel_during_enable_invalidates_request(native, hass_admin_user, step):
    from custom_components.hottub_manager.persistent_schedule import enable

    actor = hass_admin_user.id
    review = review_record(actor, SOURCE, native.entry.data, native.entry.options)

    async def load():
        if step == "load":
            native.generation += 1
        return review

    async def save(_review):
        native.generation += 1

    with (
        patch.object(native, "automatic_enabled", return_value=True),
        patch.object(native.restart_review, "async_load", side_effect=load),
        patch.object(native.schedule_store, "async_save", side_effect=save),
    ):
        assert (await enable(native, actor))["status"] == "automatic_disarmed"
        assert native.persistent is None


async def test_persistent_retry_keeps_preference_without_authority(native):
    from custom_components.hottub_manager.persistent_schedule import PersistentSchedule

    schedule = PersistentSchedule(native, {"actor": "admin"})
    schedule.attach()
    with (
        patch.object(native, "automatic_enabled", return_value=True),
        patch.object(
            native, "start_automatic", side_effect=[PermissionError, OSError]
        ) as start,
    ):
        schedule.busy = True
        schedule.updated()
        await schedule.check()
        start.assert_not_called()
        schedule.busy = False
        await schedule.check()
        assert native.automatic_outcome == "administrator_unavailable"
        await schedule.check()
        assert native.automatic_outcome == "schedule_check_failed"
        assert native.persistent is schedule
        assert not native._automatic_running()
        schedule.detach()
