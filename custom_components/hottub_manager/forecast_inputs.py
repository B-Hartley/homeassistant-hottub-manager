"""Build advisory and display forecasts from the same snapshot of tariff inputs."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial

from .advisory import forecast
from .evening_comparison import compare_evening
from .fallback import fallback
from .native_schedule import timing_water
from .observation_inputs import LearningInputs
from .schedule import Occurrence
from .thermal import ThermalModel
from .learning import planning_gain
from .thermostat_model import Hysteresis


def _empty(status):
    return {"status": status, "target": None, "cost": None, "heat_start": None}


def _band(switching, heating):
    if switching["hysteresis_status"] != "provisional" or type(heating) is not bool:
        return None
    try:
        return Hysteresis(switching["hysteresis_start_offset"], switching["hysteresis_stop_offset"])
    except ValueError:
        return None


@dataclass(frozen=True, slots=True, kw_only=True)
class ForecastInputs:
    """Never pass a provisional cooling estimate to learning or control."""

    now: datetime
    upcoming: tuple[Occurrence, ...]
    zone: str
    net_rate: float
    observation: LearningInputs
    model: dict
    power: float | None
    cheap: float | None
    standard: float | None
    rate_source: str
    native_rates: tuple
    events: tuple

    @property
    def session(self):
        return self.upcoming[0] if self.upcoming else None

    @property
    def can_price(self) -> bool:
        return (
            self.observation.ambient is not None
            and self.model["loss"] is not None
            and self.model["gain"] is not None
            and self.rate_source != "native_unavailable"
            and self.power is not None
            and self.power > 0
            and (bool(self.native_rates) or (self.cheap is not None and self.standard is not None))
        )

    def _timing(self):
        """Estimate heat start and readiness without depending on tariff information."""
        session = self.session
        if session is None:
            return None, None, "No upcoming session"
        water = self.observation.water
        physical = self.observation.physical
        if physical["spa_water_report_may_be_held"]:
            return (
                None,
                None,
                "Water report may be held or unsettled; awaiting circulation evidence",
            )
        if water is None:
            reason = (
                "Spa packet reports no water temperature"
                if physical["spa_thermal_status"] == "packet_water_unknown"
                else "Waiting for usable water temperature"
            )
            return None, None, reason
        ambient = self.observation.ambient
        if ambient is None or self.model["loss"] is None or self.model["gain"] is None:
            duration = timedelta(hours=max(0, session.target - water) / self.net_rate)
            start = session.start - duration
            return (
                start,
                max(self.now, start) + duration,
                "Fallback estimate only: no learned heat-loss model",
            )

        thermal = ThermalModel(self.model["loss"], planning_gain(self.model), 1)
        horizon = max(0, (session.start - self.now).total_seconds() / 3600)
        try:
            duration, _ = thermal.late_heat(water, ambient, horizon, session.target)
        except ValueError:
            return self.now, None, "Learned model predicts deadline may be unreachable"
        return (
            max(self.now, session.start - timedelta(hours=duration)),
            max(self.now, session.start),
            "Conservative learned closed-cover forecast; 15% slow-heating allowance, constant outside temperature",
        )

    async def _priced(self, executor, water, **options):
        thermal = ThermalModel(self.model["loss"], planning_gain(self.model), self.power)
        return await executor(
            partial(
                forecast,
                thermal,
                water,
                self.observation.ambient,
                self.now,
                self.upcoming,
                self.zone,
                self.cheap or 0,
                self.standard or 0,
                self.events,
                native_rates=self.native_rates,
                **options,
            )
        )

    def _fallback(self, water):
        return fallback(self.now, self.session, water, self.net_rate, self.zone, self.events)

    async def advice(self, executor, *, grid_blocked, switching, committed):
        """Use measured inputs only and preserve the reason for a blocked plan."""
        if self.observation.native_blocked:
            return _empty("native_mode_inhibited")
        if grid_blocked:
            return _empty("grid_blocked_or_unknown")
        if self.session is None:
            return self._fallback(None)
        if self.rate_source == "native_unavailable":
            return _empty("native_rates_unavailable")
        water = self.observation.water
        if water is not None and 28 <= water <= 40 and self.can_price:
            heating = self.observation.heating
            try:
                plan = await self._priced(
                    executor,
                    water,
                    heating=heating,
                    band=_band(switching, heating),
                    committed=committed,
                )
            except ValueError:
                plan = _empty("invalid_planning_inputs")
            if plan["status"] not in (
                "awaiting_calibration_or_tariffs",
                "native_rates_incomplete",
                "invalid_planning_inputs",
            ):
                return plan
        plan = self._fallback(water)
        if plan["status"] == "fallback_unavailable":
            physical = self.observation.physical
            if physical["spa_thermal_status"] == "packet_water_unknown":
                return {**plan, "status": "packet_water_unknown", "method": None}
            if physical["spa_water_report_may_be_held"]:
                return {**plan, "status": "water_measurement_uncertain", "method": None}
        return plan

    async def _estimate(self, executor, lower):
        plan = self._fallback(lower)
        if not 28 <= lower <= 40 or not self.can_price:
            return plan
        try:
            candidate = await self._priced(executor, lower, heating=False)
        except ValueError:
            return plan
        if candidate.get("status") in ("advisory", "active_session", "infeasible", "no_booking"):
            return candidate
        return plan

    async def display(self, executor, advice, *, blocked, lower):
        """Apply display-only adjustments after the physical plan has been evaluated."""
        start, ready, reason = self._timing()
        if advice.get("status")=="water_change":
            start,ready,reason=None,None,"Water change active; learning and scheduling suspended"
        session = self.session
        basis = "reported_water" if self.observation.water is not None else "unavailable"
        if session is not None and self.observation.water is None and not blocked:
            held = self.observation.physical["spa_water_report_may_be_held"]
            if held and advice.get("status") in (
                "fallback_unavailable",
                "water_measurement_uncertain",
                "awaiting_calibration_or_tariffs",
                "invalid_planning_inputs",
            ):
                advice = _empty("water_measurement_uncertain")
            if lower is not None:
                advice = await self._estimate(executor, lower)
                start, ready = advice.get("heat_start"), None
                if 28 <= lower <= 40:
                    basis = "estimated_cooling_lower"
                    reason = (
                        "Water report is not independently qualified by settled circulation; lower provisional cooling estimate used for display only"
                        if held
                        else "Provisional cooling estimate: planning from the lower allowance; not measured or authorized"
                    )
                else:
                    reason = (
                        "Cooling estimate outside planning range; water-dependent forecast withheld"
                    )
        if (
            advice.get("status") == "no_booking"
            and session is not None
            and session.start >= self.now + timedelta(hours=24)
        ):
            advice = {**advice, "status": "outside_forecast_horizon", "cost": None}
            reason = "Next session is outside the 24-hour tariff forecast window"
            if basis == "estimated_cooling_lower":
                reason += "; water temperature is estimated, not measured"
        return {
            "forecast_basis": basis,
            "tariff_status": advice["status"],
            "forecast_method": advice.get("method"),
            "forecast_maintenance": advice.get("maintenance_forecast"),
            "forecast_timeline": advice.get("timeline", []),
            "forecast_cost": advice["cost"],
            "forecast_heat_start": advice["heat_start"],
            "estimated_heat_start": start,
            "estimated_ready": ready,
            "reason": reason,
        }

    def evening(self, cooling, *, blocked, outage_clear):
        """Compare costs at standby without affecting the active program."""
        physical = self.observation.physical
        water, basis = timing_water(physical, cooling)
        eligible = (
            not blocked
            and outage_clear
            and self.observation.quiet
            and physical.get("spa_physical_target") == 28
            and physical.get("spa_physical_heating") is False
            and physical.get("spa_physical_pump1") == "Off"
            and physical.get("spa_physical_pump2") == "Off"
        )
        return compare_evening(
            self.now,
            self.session,
            zone=self.zone,
            water=water,
            water_basis=basis,
            ambient=self.observation.ambient,
            model=self.model,
            power=self.power,
            cheap=self.cheap,
            standard=self.standard,
            rates=self.native_rates,
            events=self.events,
            eligible=eligible,
        )
