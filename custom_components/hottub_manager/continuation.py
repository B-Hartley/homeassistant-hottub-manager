"""One-use handover of a running native scheduler across a clean restart."""

import logging
from dataclasses import dataclass
from time import time

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store

from .restart_review import acknowledged_setpoint, matches_review

_LOGGER = logging.getLogger(__name__)
MAX_RESTART_SECONDS = 900


def _store(owner):
    return Store(
        owner.hass, 1, f"hottub_manager.{owner.entry.entry_id}.running", private=True
    )


@dataclass(frozen=True)
class Continuation:
    """A request to revalidate the current plan. It contains no desired target."""

    actor: str
    operation: str
    stopped: float

    async def matches(self, journal, review):
        record = await journal.acknowledged_record()
        return (
            self.actor == review["actor"]
            and acknowledged_setpoint(record, review["source"])
            and record["operation"] == self.operation
            and 0 <= time() - self.stopped <= MAX_RESTART_SECONDS
            and not await journal.pending()
        )


async def close_for_restart(owner):
    """Revoke and drain first. A cancelled or faulted controller has no successor."""
    if owner.closed:
        return
    runtime = owner.runtime
    active = (
        owner.persistent is None
        and owner.keep_running
        and owner._automatic_running()
        and runtime is not None
        and runtime.automatic_epoch is not None
        and not runtime.supervised.actuator.faulted
        and runtime.release_claim is None
    )
    actor = runtime.automatic_actor if active else None
    await owner.close()
    if not actor or not owner.keep_running or runtime.supervised.actuator.faulted:
        return
    try:
        record = await owner.journal.acknowledged_record()
        source = runtime.transport.source_identity
        saved = await owner.restart_review.async_load()
        if (
            acknowledged_setpoint(record, source)
            and matches_review(
                saved, actor, source, owner.entry.data, owner.entry.options
            )
            and not await owner.journal.pending()
        ):
            await _store(owner).async_save(
                {"actor": actor, "operation": record["operation"], "stopped": time()}
            )
    except Exception:  # noqa: BLE001 - optional handover must not break unloading.
        _LOGGER.warning("Could not save scheduler handover. Resume manually")


async def setup_continuation(hass, entry, owner):
    """Consume once, before any command. Never replay a failed activation."""

    async def shutdown(_event):
        await close_for_restart(owner)

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown)
    )
    store = _store(owner)
    try:
        from .persistent_schedule import restore_preference

        if await restore_preference(owner):
            return
        raw = await store.async_load()
        if raw is None:
            return
        await store.async_remove()
        ticket = Continuation(**raw)
        if (
            not isinstance(ticket.actor, str)
            or not 0 <= time() - ticket.stopped <= MAX_RESTART_SECONDS
        ):
            return
    except Exception:  # noqa: BLE001 - fail closed, keep observation available.
        _LOGGER.warning("Invalid scheduler handover. Resume manually")
        return
    owner.continuation = ticket

    async def restore(_hass):
        if owner.closed or owner.continuation is not ticket:
            return
        try:
            await entry.runtime_data.async_refresh()
            if owner.closed or owner.continuation is not ticket:
                return
            result = await owner.start_automatic(
                ticket.actor, resume=True, keep_running=True, continuation=ticket
            )
            if result["status"] != "automatic_started":
                owner.automatic_outcome = result.get("reason", result["status"])
                _LOGGER.warning(
                    "Scheduler handover blocked (%s)", owner.automatic_outcome
                )
        except Exception:  # noqa: BLE001 - avoid logging credentials or transport details.
            owner.automatic_outcome = "handover_failed"
            _LOGGER.warning("Scheduler handover failed. Resume manually")
        finally:
            owner.continuation = None

    entry.async_on_unload(async_at_started(hass, restore))
