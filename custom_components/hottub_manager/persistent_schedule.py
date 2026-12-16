"""Durable scheduling preference. The runtime alone authorizes thermostat writes."""

from homeassistant.helpers.start import async_at_started

from .ha_supervised_evidence import administrator
from .restart_review import acknowledged_setpoint, matches_review


class PersistentSchedule:
    """Reconcile one reviewed installation on coordinator updates, including after boot."""

    def __init__(self, owner, review):
        self.owner = owner
        self.review = review
        self.actor = review["actor"]
        self.busy = False
        self.unsubscribe = None

    async def matches(self, journal, review):
        return (
            self.review == review
            and acknowledged_setpoint(
                await journal.acknowledged_record(), review["source"]
            )
            and not await journal.pending()
        )

    def attach(self):
        self.owner.persistent = self
        self.unsubscribe = self.owner.entry.runtime_data.async_add_listener(
            self.updated
        )

    def detach(self):
        if self.unsubscribe:
            self.unsubscribe()
            self.unsubscribe = None
        self.owner.persistent = None

    def ready(self):
        owner = self.owner
        return (
            owner.persistent is self
            and owner.automatic_enabled()
            and not self.busy
            and not owner._automatic_running()
            and owner.entry.runtime_data.last_update_success
        )

    def updated(self):
        if self.ready():
            self.owner.hass.async_create_task(
                self.check(), "Hot Tub Manager scheduled resume"
            )

    async def check(self):
        owner = self.owner
        if not self.ready():
            return
        self.busy = True
        try:
            result = await owner.start_automatic(
                self.actor, resume=True, keep_running=True, continuation=self
            )
            reason = result.get("reason", result["status"])
        except PermissionError:
            reason = "administrator_unavailable"
        except Exception:  # noqa: BLE001 - keep the request, never grant permission on errors.
            reason = "schedule_check_failed"
        finally:
            self.busy = False
        if owner.persistent is self and not owner._automatic_running():
            owner.automatic_outcome = reason


async def enable(owner, actor):
    """Remember an explicit administrator request for the reviewed native installation."""
    generation = owner.generation
    async with owner.action_lock:
        if not await administrator(owner.hass, actor):
            raise PermissionError("Active administrator required")
        if (
            not owner.automatic_enabled()
            or owner.entry.options.get("control_strategy") != "native"
        ):
            return {"status": "automatic_disabled"}
        if owner.persistent is not None:
            return {"status": "schedule_enabled"}
        if owner.power_down_wait or owner.continuation or owner._automatic_running():
            return {"status": "control_already_requested"}
        saved = await owner.restart_review.async_load()
        if not isinstance(saved, dict) or not matches_review(
            saved, actor, saved.get("source"), owner.entry.data, owner.entry.options
        ):
            return {"status": "restart_review_required"}
        schedule = PersistentSchedule(owner, saved)
        if generation != owner.generation or owner.closed:
            return {"status": "automatic_disarmed"}
        await owner.schedule_store.async_save(saved)
        if generation != owner.generation or owner.closed:
            return {"status": "automatic_disarmed"}
        schedule.attach()
    await schedule.check()
    return {
        "status": "schedule_enabled"
        if owner.persistent is schedule
        else "automatic_disarmed"
    }


async def restore_preference(owner):
    saved = await owner.schedule_store.async_load()
    if saved is None:
        return False
    if not isinstance(saved, dict) or not matches_review(
        saved,
        saved.get("actor"),
        saved.get("source"),
        owner.entry.data,
        owner.entry.options,
    ):
        owner.automatic_outcome = "restart_review_required"
        return True
    schedule = PersistentSchedule(owner, saved)

    async def started(_hass):
        if owner.persistent is schedule:
            schedule.attach()
            await schedule.check()

    owner.persistent = schedule
    owner.entry.async_on_unload(async_at_started(owner.hass, started))
    return True
