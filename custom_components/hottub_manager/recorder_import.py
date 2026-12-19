"""Bounded administrator-requested Recorder backfill and read-only preview."""
from datetime import timedelta
from .source_config import source_config
from homeassistant.components.recorder import get_instance,history
from homeassistant.util import dt as dt_util
from .recorder_normalize import normalize
from .history_import import replay,exclude_water_changes
from .historical_segments import segments
from .learning import estimate,diagnostics
from .hysteresis_learning import learn,from_recorder,historical_summary


def import_bindings(entry):
    config=source_config(entry)
    if config.get("learn_from_mode") is not True:
        raise ValueError("Enable thermal learning and verify legacy heater semantics before importing")
    activity=entry.options.get("activity_bindings",{})
    bindings={"climate":config.get("thermostat"),"outside":config.get("outside"),
              "lid":activity.get("lid"),"jets":activity.get("jets")}
    if not all(bindings.values()):
        raise ValueError("Map thermostat, outside, lid and jets first")
    if activity.get("jets_second"):
        bindings["jets_second"]=activity["jets_second"]
    return bindings


def comparison(existing,candidate,imported):
    """Compare bounded cohorts without claiming that more episodes mean better accuracy."""
    current=estimate(existing)
    proposed=estimate(candidate)
    warnings=[]
    if not candidate:
        warnings.append("no_qualified_episodes")
    for key in ("loss","gain"):
        if proposed[key] is None:
            warnings.append("candidate_"+key+"_unavailable")
        if current[key] is not None and proposed[key] is None:
            warnings.append("replacement_would_lose_"+key)
    return {"existing":{"episode_count":len(existing),"historically_imported":imported,
                        **current},
            "candidate":{"episode_count":len(candidate),**proposed},
            "difference":{key:(proposed[key]-current[key]
                               if proposed[key] is not None and current[key] is not None else None)
                          for key in ("loss","gain","cooling_count","heating_count")},
            "warnings":warnings}


def query_history(hass,bindings,start,end,water_changes=()):
    histories=history.get_significant_states(hass,start,end,
        entity_ids=list(bindings.values()),include_start_time_state=True,
        significant_changes_only=False,minimal_response=False,no_attributes=False)
    changes=exclude_water_changes(normalize(histories,bindings),water_changes,start.timestamp(),end.timestamp())
    # Recorder stores changes, not a heartbeat. Allow stable cover/pump
    # classification for a bounded day; explicit unknown still breaks replay.
    episodes=replay(changes,start.timestamp(),end.timestamp(),
        {"water":900,"heating":900,"ambient":1800,"profile":86400})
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
    observations=list(from_recorder(
        s for s in histories.get(bindings["climate"],())
        if not any(a<=s.last_updated.timestamp()<=(b if b is not None else end.timestamp())
                   for a,b in water_changes)))
    return chosen,{**learn(observations),**details,
                   "historical_switching_provisional":historical_summary(observations)}


async def import_history(hass,observer,days,replace_existing=False,*,dry_run=False):
    """Preview is read-only even if replace_existing is also supplied.

    Query Recorder without holding the live calibration lock. A real import
    refuses to replace a cohort changed while querying, or one with changed
    source bindings. Never reuse a preview as authority to write.
    """
    if type(days) is not int or not 1<=days<=14:
        raise ValueError("History interval must be 1 to 14 days")
    if type(replace_existing) is not bool or type(dry_run) is not bool:
        raise ValueError("Invalid history import flags")
    observer.ensure_active()
    entry=observer.entry
    bindings=import_bindings(entry)
    calibration=observer.calibration
    maintenance=getattr(observer,"maintenance",None)
    if maintenance is not None:
        await maintenance.load()
    water_changes=tuple(tuple(row) for row in maintenance.water_changes) if maintenance else ()
    async with calibration.lock:
        baseline=tuple(calibration.episodes)
        imported=calibration.imported
        if not dry_run and not replace_existing and (baseline or imported):
            raise ValueError("Calibration already contains observations or an import")
    end=dt_util.utcnow()
    start=end-timedelta(days=days)
    episodes,thresholds=await get_instance(hass).async_add_executor_job(
        lambda:query_history(hass,bindings,start,end,water_changes) if water_changes else query_history(hass,bindings,start,end))
    candidate=list(episodes)[-400:]
    async with calibration.lock:
        # The bounded query need not delay unload. A returned result can only
        # enter the save boundary while this exact observer is still active.
        with observer.operation():
            if import_bindings(entry)!=bindings or getattr(entry,"runtime_data",observer) is not observer:
                raise ValueError("History sources changed during import; retry")
            existing=tuple(calibration.episodes)
            report={"imported":0,"status":"no_qualified_episodes" if not candidate else "preview",
                    "dry_run":dry_run,"candidate_count":len(candidate),
                    "window_start":start.isoformat(),"window_end":end.isoformat(),
                    "comparison":comparison(existing,candidate,calibration.imported),
                    **estimate(candidate),**diagnostics(candidate),**thresholds}
            if dry_run or not candidate:
                return report
            if (maintenance is not None and (maintenance.uncertain or
                    tuple(tuple(row) for row in maintenance.water_changes)!=water_changes)):
                raise ValueError("Water change history changed during import; retry")
            if existing!=baseline or calibration.imported!=imported:
                raise ValueError("Calibration changed during import; retry or use dry_run")
            await calibration.save_locked(candidate,True)
            observer.collector.reset()
    if not observer.closed:
        await observer.async_request_refresh()
    return {**report,"imported":len(candidate),"status":"imported"}
