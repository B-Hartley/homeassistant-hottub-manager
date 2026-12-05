"""Bounded administrator-requested Recorder backfill."""
from datetime import timedelta
from .source_config import source_config
from homeassistant.components.recorder import get_instance,history
from homeassistant.util import dt as dt_util
from .recorder_normalize import normalize
from .history_import import replay
from .historical_segments import segments
from .learning import estimate,diagnostics
from .hysteresis_learning import learn,from_recorder,historical_summary

async def import_history(hass,observer,days,replace_existing=False):
    entry=observer.entry
    if not source_config(entry).get("learn_from_mode"):
        raise ValueError("Confirm actual heater mode semantics before importing")
    activity=entry.options.get("activity_bindings",{})
    bindings={"climate":source_config(entry).get("thermostat"),"outside":source_config(entry).get("outside"),
              "lid":activity.get("lid"),"jets":activity.get("jets")}
    if not all(bindings.values()):
        raise ValueError("Map thermostat, outside, lid and jets first")
    if activity.get("jets_second"):
        bindings["jets_second"]=activity["jets_second"]
    # Import only once, before live calibration has accumulated, avoiding
    # duplicate or overlapping training intervals with existing samples.
    async with observer.calibration.lock:
        if not replace_existing and (observer.calibration.episodes or observer.calibration.imported):
            raise ValueError("Calibration already contains observations or an import")
        end=dt_util.utcnow()
        start=end-timedelta(days=days)
        def query():
            histories=history.get_significant_states(hass,start,end,
                entity_ids=list(bindings.values()),include_start_time_state=True,
                significant_changes_only=False,minimal_response=False,no_attributes=False)
            changes=normalize(histories,bindings)
            # Recorder stores changes, not a heartbeat. Allow stable cover/pump
            # classification for a bounded day; explicit unknown still breaks replay.
            # Temperature and heater samples retain their stricter freshness limits.
            episodes=replay(changes,start.timestamp(),end.timestamp(),
                {"water":900,"heating":900,"ambient":1800,"profile":86400})
            # Select one method, never combine overlapping observations.
            sparse,rejections=segments(changes,start.timestamp(),end.timestamp())
            base=estimate(episodes[-400:])
            candidate=estimate(sparse[-400:])
            score=lambda m:(m["loss"] is not None and m["gain"] is not None,
                            m["loss"] is not None,m["cooling_count"],m["heating_count"])
            method="bounded_segments" if score(candidate)>score(base) else "strict_replay"
            chosen=sparse if method=="bounded_segments" else episodes
            details={"history_method":method,"strict_episode_count":len(episodes),
                     "bounded_episode_count":len(sparse),"bounded_rejections":rejections,
                     "bounded_model":candidate,"strict_model":base}
            observations=list(from_recorder(histories.get(bindings["climate"],())))
            return chosen,{**learn(observations),**details,
                           "historical_switching_provisional":historical_summary(observations)}
        episodes,thresholds=await get_instance(hass).async_add_executor_job(query)
        if not episodes:
            return {"imported":0,"status":"no_qualified_episodes",**diagnostics([]),**thresholds}
        await observer.calibration.save_locked(episodes,True)
        observer.collector.reset()
    await observer.async_request_refresh()
    return {"imported":min(400,len(episodes)),"status":"imported",
            **estimate(episodes[-400:]),**diagnostics(episodes[-400:]),**thresholds}
