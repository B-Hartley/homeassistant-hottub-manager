"""Single-use native resume request. Waiting never arms the actuator."""

import asyncio
from time import monotonic

from homeassistant.util import dt as dt_util

from .actuator import packet_native_ready, valid
from .controller_runtime import MANUAL_HOLD_SECONDS
from .event_inputs import control_events, read_events
from .ha_supervised_evidence import grid_blockers, planned_power_down
from .restart_review import acknowledged_setpoint
from .target_program import native_baseline

MAX_WAIT_SECONDS = 3 * 3600


def event_end(owner, now):
    """Retain a confirmed end even if the feed drops the event early."""
    feed = read_events(owner.hass.states, owner.entry.options, now)
    return max(
        (
            event.end.timestamp()
            for event in control_events(feed.events)
            if event.confirmed
            and event.kind == "down"
            and event.start.timestamp() <= now.timestamp() < event.end.timestamp()
        ),
        default=0,
    )


async def queue_if_planned(owner, actor, generation, local, keep_running):
    """Called under the action lock after grid alone prevented a verified resume."""
    runtime = owner.runtime
    record = await runtime.journal.acknowledged_record()
    if not acknowledged_setpoint(record, runtime.transport.source_identity):
        return None
    actual = await asyncio.wait_for(runtime.transport.read(), 15)
    if not (
        packet_native_ready(actual)
        and valid(actual, actual.target)
        and actual.step == 0.5
        and native_baseline(actual.target)
        and actual.target <= 28
        and record["target"] == 28
    ):
        return None
    grid = await owner._grid_sample()
    now = dt_util.now()
    if (
        not planned_power_down(
            owner.hass.states, owner.entry.options, now, grid_sample=grid
        )
        or await runtime.journal.pending()
        or owner.closed
        or generation != owner.generation
        or not owner.automatic_enabled()
    ):
        return None
    wait = PowerDownWait(owner, actor, record, actual.target, local, keep_running)
    wait.not_before = event_end(owner, now)
    wait.unsubscribe = owner.entry.runtime_data.async_add_listener(wait.updated)
    owner.power_down_wait = wait
    owner.automatic_outcome = None
    return {"status": "waiting_for_power_down"}


class PowerDownWait:
    """Observe normal coordinator updates until the event ends, without polling the spa."""

    def __init__(self, owner, actor, record, target, local, keep_running):
        self.owner = owner
        self.actor = actor
        self.record = record
        self.target = target
        self.local = local
        self.keep_running = keep_running
        self.started = self.stable_since = monotonic()
        self.not_before = 0
        self.unsubscribe = None
        self.checking = False

    def stop(self):
        if self.unsubscribe is not None:
            self.unsubscribe()
            self.unsubscribe = None
        if self.owner.power_down_wait is self:
            self.owner.power_down_wait = None

    def updated(self):
        if not self.checking and self.owner.power_down_wait is self:
            self.checking = True
            self.owner.hass.async_create_task(
                self.check(), "Hot Tub Manager grid clearance"
            )

    def credit_manual_hold(self, runtime):
        # Only credit time at the same continuously observed manual baseline.
        if runtime.manual_hold and runtime.automatic_baseline == self.target:
            runtime.manual_hold_until = min(
                runtime.manual_hold_until, self.stable_since + MANUAL_HOLD_SECONDS
            )

    async def check(self):
        owner = self.owner
        if owner.power_down_wait is not self or owner.closed:
            return
        outcome = "power_down_wait_failed"
        try:
            observer = owner.entry.runtime_data
            data = observer.data or {}
            self.not_before = max(self.not_before, event_end(owner, dt_util.now()))
            if monotonic() - self.started >= MAX_WAIT_SECONDS:
                outcome = "power_down_wait_expired"
            elif not owner.automatic_enabled() or not observer.last_update_success:
                outcome = "power_down_source_changed"
            elif (
                data.get("spa_status") != "fresh_high_range"
                or data.get("spa_target_agreement") != "match"
            ):
                self.stable_since = monotonic()
                self.checking = False
                return
            elif data.get("spa_physical_target") != self.target:
                outcome = "power_down_target_changed"
            else:
                grid = await owner._grid_sample()
                now = dt_util.now()
                self.not_before = max(self.not_before, event_end(owner, now))
                if now.timestamp() < self.not_before or grid_blockers(
                    owner.hass.states, owner.entry.options, now, grid_sample=grid
                ):
                    self.checking = False
                    return
                if owner.power_down_wait is not self or owner.closed:
                    return
                result = await owner.start_automatic(
                    self.actor, resume=True, keep_running=self.keep_running, queued=self
                )
                outcome = result.get("reason", result["status"])
        except Exception:  # noqa: BLE001 - a failed check cannot grant permission or trigger a retry.
            outcome = "power_down_wait_failed"
        finally:
            if self.checking and owner.power_down_wait is self:
                self.stop()
                if outcome != "automatic_started":
                    owner.automatic_outcome = outcome
