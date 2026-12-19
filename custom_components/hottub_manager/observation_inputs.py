"""Read-only decisions about which measurements can be used in a refresh."""

from dataclasses import dataclass
from datetime import datetime

from .activity import Signals, observed_profile
from .episode_collection import Sample
from .event_inputs import Feed, active_down, control_events, read_events
from .grid_inputs import GridInputs, read_grid
from .hysteresis_learning import Observation
from .model_validation import Reading
from .spa_transport import Frame
from .switching_candidates import Packet


@dataclass(frozen=True, slots=True)
class GridConditions:
    """Keep known constraints separate from the stricter proof of a clear grid."""

    grid: GridInputs
    feed: Feed
    planning_events: tuple
    event_down: bool
    native_clear: bool

    @property
    def feed_unknown(self) -> bool:
        return self.feed.status not in ("fresh", "not_configured")

    @property
    def blocked(self) -> bool:
        return self.grid.blocked or self.event_down or self.feed_unknown

    @property
    def clear(self) -> bool:
        if self.blocked or self.grid.outage != "clear":
            return False
        return self.grid.power_down == "clear" or (
            self.grid.power_down == "not_configured" and self.native_clear
        )

    def blocking_reason(self, now: datetime, native_mode: str | None) -> str:
        blockers = []
        for name in ("outage", "power_down"):
            status = getattr(self.grid, name)
            if status in ("active", "unknown"):
                blockers.append(f"{name}_{status}")
        if self.event_down:
            blockers.append(
                "joined_power_down_active"
                if active_down(self.feed, now)
                else "power_down_advance_margin"
            )
        if self.feed_unknown:
            blockers.append("event_feed_" + self.feed.status)
        if native_mode:
            blockers.append("native_mode_" + native_mode)
        return ", ".join(blockers) or "clear"


def grid_conditions(states, options, now: datetime) -> GridConditions:
    """Re-read at each decision point, including under the session mutation lock."""
    grid = read_grid(states, options)
    feed = read_events(states, options, now)
    events = control_events(feed.events)
    return GridConditions(
        grid,
        feed,
        events,
        active_down(Feed(events, feed.status), now),
        bool(options.get("octopus_power_down_events")) and feed.status == "fresh",
    )


@dataclass(frozen=True, slots=True)
class LearningInputs:
    """One physical observation. Water is None for held or uncertain reports."""

    timestamp: float
    frame: Frame | None
    physical: dict
    signals: Signals
    water: float | None
    ambient: float | None
    heating: bool | None
    enabled: bool
    refill: bool = False
    power_kw: float | None = None

    @property
    def profile(self) -> str:
        if self.signals.lid == "closed" and self.signals.jets is False:
            return "closed"
        return observed_profile(self.signals).value

    @property
    def quiet(self) -> bool:
        return (
            self.signals.people is False
            and self.signals.jets is False
            and self.signals.lid == "closed"
        )

    @property
    def matched(self) -> bool:
        return (
            self.physical["spa_status"] == "fresh_high_range"
            and self.physical["spa_target_agreement"] == "match"
        )

    @property
    def native_blocked(self) -> bool:
        return self.physical["spa_native_mode"] not in ("ready", "legacy_unknown", "unavailable")

    @property
    def cold(self) -> bool:
        water = self.physical.get("spa_physical_water")
        return type(water) in (int, float) and water < 28

    @property
    def _eligible(self) -> bool:
        return self.enabled and self.matched and not self.native_blocked

    @property
    def _idle_packet(self) -> bool:
        """Continuity evidence may be valid even when the water report is held."""
        return (
            self.enabled
            and self.matched
            and self.quiet
            and self.frame is not None
            and self.physical["spa_thermal_source"] == "packet"
            and self.physical["spa_native_mode"] == "ready"
            and type(self.frame.circulation) is bool
            and self.physical["spa_physical_pump1"] == "Off"
            and self.physical["spa_physical_pump2"] == "Off"
        )

    def sample(self) -> Sample | None:
        if not self._eligible or self.water is None or self.ambient is None or self.heating is None:
            return None
        cohort = "normal"
        if self.water < 28 or self.refill:
            if (self.heating is not True or not self.quiet or self.frame is None
                    or self.physical["spa_thermal_source"] != "packet"
                    or self.physical.get("spa_water_sampling") != "flow_sample"
                    or self.frame.circulation is not True
                    or (self.frame.pump1,self.frame.pump2) != ("Off","Off")):
                return None
            cohort = "refill" if self.refill else "cold_recovery"
        return Sample(self.timestamp, self.water, self.ambient, self.heating, self.profile,
                      cohort, self.power_kw if self.heating is True else None)

    def _measured_water(self) -> float | None:
        if self.physical["spa_water_sampling"] in ("flow_sample", "post_flow_report"):
            return self.water
        return None

    def validation(self, sample: Sample | None) -> tuple[Reading | None, bool]:
        """Only flow-qualified measurements may be cooling endpoints."""
        if self.refill or self.cold or (
                sample is not None and sample.cohort != "normal"):
            return None, False
        if self._idle_packet and self.heating is False and self.ambient is not None:
            frame = self.frame
            measured = self._measured_water()
            return Reading(
                frame.received, measured, self.ambient, False, frame.target, frame.sequence
            ), True
        if sample is None or sample.profile != "closed":
            return None, False
        stamp = (
            self.frame.received
            if self.physical["spa_thermal_source"] == "packet"
            else sample.timestamp
        )
        return Reading(stamp, sample.water, sample.ambient, sample.heating), False

    def switching(self, clear: bool) -> Observation | None:
        if (
            not clear
            or not self._eligible
            or self.profile != "closed"
            or self.refill
            or self.cold
            or self.water is None
            or self.heating is None
        ):
            return None
        return Observation(
            self.timestamp, self.water, self.physical["spa_physical_target"], self.heating
        )

    def candidate(self, clear: bool) -> Packet | None:
        """Keep natural candidates independent of the stricter switching cohort."""
        if not clear or self.refill or self.cold or not self._idle_packet or type(self.heating) is not bool:
            return None
        frame = self.frame
        measured = self._measured_water()
        return Packet(frame.received, frame.sequence, frame.target, self.heating, measured)
