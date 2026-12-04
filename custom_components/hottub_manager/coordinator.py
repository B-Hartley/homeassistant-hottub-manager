"""Read-only observer; deliberately contains no actuator."""
from datetime import timedelta, timezone
from .episode_collection import Collector, Sample
from .calibration_store import Calibration
from .thermal import ThermalModel
from math import isfinite
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
import logging
from .activity_inputs import read_signals
from .activity import classify, observed_profile, Activity
from .schedule_settings import default_settings, validate_settings, expand

_LOGGER = logging.getLogger(__name__)

def numeric(value):
    try:
        value=float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None

class Observer(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name="Hot Tub Manager", config_entry=entry,
                         update_interval=timedelta(seconds=30))
        self.entry=entry
        self.previously_occupied=False
        self.collector=Collector()
        self.calibration=Calibration(hass,entry.entry_id)
        self.settings=entry.options.get("schedule",default_settings(entry.data["normal_target"]))
        validate_settings(self.settings,entry.data["finish_threshold"],40,hass.config.time_zone)

    async def _async_setup(self):
        await self.calibration.load()

    async def _async_update_data(self):
        config=self.entry.data
        source=self.hass.states.get(config["thermostat"])
        available=source is not None and source.state not in ("unknown","unavailable")
        water=numeric(source.attributes.get("current_temperature")) if available else None
        requested=numeric(source.attributes.get("temperature")) if available else None
        outside=self.hass.states.get(config.get("outside",""))
        ambient=numeric(outside.state) if outside and outside.attributes.get("unit_of_measurement")=="°C" else None
        now=dt_util.now()
        sessions=expand(self.settings,now.date()-timedelta(days=1),14,self.hass.config.time_zone,config["finish_threshold"],40)
        upcoming=[o for o in sessions if o.end>now]
        session=upcoming[0] if upcoming else None
        ready_by=None
        heat_at=None
        reason="No upcoming session"
        if session:
            reason="Waiting for usable water temperature"
            if water is not None:
                duration=timedelta(hours=max(0,session.target-water)/config["net_rate"])
                heat_at=session.start-duration
                ready_by=max(now,heat_at)+duration
                reason="Fallback estimate only: no learned heat-loss model"
        signals=read_signals(self.hass.states,self.entry.options.get("activity_bindings",{}))
        activity=classify(signals,self.previously_occupied)
        profile="closed" if signals.lid=="closed" and signals.jets is False else observed_profile(signals).value
        heating=source.state=="heat" if available and source.state in ("heat","off") else None
        # Collect only when the user explicitly opts in and has mapped the cover and jets.
        # The source must report actual heater activity via its mode (Spa Client semantics).
        sample=None
        if config.get("learn_from_mode",False) and water is not None and ambient is not None and heating is not None:
            sample=Sample(now.timestamp(),water,ambient,heating,profile)
        episode=self.collector.push(sample)
        if episode is not None:
            await self.calibration.add(episode)
        model=self.calibration.model()
        if session and water is not None and ambient is not None and model["loss"] is not None and model["gain"] is not None:
            # Power is irrelevant to temperature-only prediction; no cost estimate here.
            thermal=ThermalModel(model["loss"],model["gain"],1)
            horizon=max(0,(session.start-now).total_seconds()/3600)
            try:
                duration,_=thermal.late_heat(water,ambient,horizon,session.target)
                heat_at=max(now,session.start-timedelta(hours=duration))
                ready_by=max(now,session.start)
                reason="Provisional learned closed-cover forecast; constant outside temperature"
            except ValueError:
                heat_at=now
                ready_by=None
                reason="Learned model predicts deadline may be unreachable"

        if activity == Activity.OCCUPIED:
            self.previously_occupied=True
        elif activity == Activity.POSSIBLY_FINISHED:
            self.previously_occupied=False
        return {"loss":model["loss"],"gain":model["gain"],"cooling_count":model["cooling_count"],"heating_count":model["heating_count"],"activity":activity.value,"usage_profile":observed_profile(signals).value,
                "lid":signals.lid,"water":water,"requested":requested,"outside":ambient,
                "heating":source.state=="heat" if available else None,
                "next_session":session.start if session else None,
                "next_target":session.target if session else None,
                "estimated_heat_start":heat_at,"estimated_ready":ready_by,
                "reason":reason,"mode":"observe_only"}
