"""Read-only observer; deliberately contains no actuator."""
from datetime import timedelta
from math import isfinite
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
import logging
from .schedule import default_week, validate_week, materialize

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
        self.week=default_week(entry.data["normal_target"])
        validate_week(self.week,entry.data["finish_threshold"],40)

    async def _async_update_data(self):
        config=self.entry.data
        source=self.hass.states.get(config["thermostat"])
        available=source is not None and source.state not in ("unknown","unavailable")
        water=numeric(source.attributes.get("current_temperature")) if available else None
        requested=numeric(source.attributes.get("temperature")) if available else None
        outside=self.hass.states.get(config.get("outside",""))
        ambient=numeric(outside.state) if outside and outside.attributes.get("unit_of_measurement")=="°C" else None
        now=dt_util.now()
        sessions=materialize(self.week,now.date()-timedelta(days=1),8,self.hass.config.time_zone)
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
        return {"water":water,"requested":requested,"outside":ambient,
                "heating":source.state=="heat" if available else None,
                "next_session":session.start if session else None,
                "next_target":session.target if session else None,
                "estimated_heat_start":heat_at,"estimated_ready":ready_by,
                "reason":reason,"mode":"observe_only"}
