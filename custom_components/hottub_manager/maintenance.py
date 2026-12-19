"""Read-only maintenance due calculation; unknown never means up to date."""
from math import isfinite

def chlorine_status(last,now,interval_days=3):
    if type(interval_days) is not int or not 1<=interval_days<=30:
        raise ValueError("Invalid reminder interval")
    if not all(type(v) in (int,float) and isfinite(v) for v in (last,now)) or not 0<=last<=now:
        return {"status":"unknown","days":None}
    age=(now-last)/86400
    return {"status":"due" if age>=interval_days else "recorded","days":round(age,2)}


# Maintenance records are local bookkeeping, never equipment or dosing control.
from datetime import datetime,timezone
import asyncio
import re

KINDS=("chlorine","filter","water")
DEFAULT_INTERVALS={"chlorine":3,"filter":0,"water":0}
SOURCES=("legacy","session","manager")
MAX_TIMESTAMP=253402300799

def timestamp(value):
    if isinstance(value,str):
        try:
            value=datetime.fromisoformat(value.replace("Z","+00:00"))
        except ValueError:
            return None
    if isinstance(value,datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return None
        try:
            value=value.timestamp()
        except (ValueError,OverflowError,OSError):
            return None
    if type(value) not in (int,float) or not isfinite(value) or not 0<=value<=MAX_TIMESTAMP:
        return None
    return value

def maintenance_options(options):
    mappings=options.get("maintenance_sources",{})
    intervals=options.get("maintenance_intervals",{})
    enabled=options.get("maintenance_logging_enabled",False)
    if not isinstance(mappings,dict) or not isinstance(intervals,dict) or type(enabled) is not bool:
        raise ValueError("Invalid maintenance preferences")
    if set(mappings)-set(KINDS) or set(intervals)-set(KINDS):
        raise ValueError("Unknown maintenance kind")
    sources={}
    for kind,entity in mappings.items():
        if not isinstance(entity,str) or not re.fullmatch(r"input_button\.[a-z0-9_]+",entity):
            raise ValueError("Select timestamped input buttons")
        sources[kind]=entity
    if len(set(sources.values()))!=len(sources):
        raise ValueError("Maintenance sources must be distinct")
    days={**DEFAULT_INTERVALS,**intervals}
    if any(type(v) is not int or not 0<=v<=730 for v in days.values()):
        raise ValueError("Invalid reminder interval")
    return sources,days,enabled

def options_from_form(data):
    result={
        "maintenance_sources":{kind:data["maintenance_"+kind+"_source"]
            for kind in KINDS if data.get("maintenance_"+kind+"_source")},
        "maintenance_intervals":{kind:data.get("maintenance_"+kind+"_days",DEFAULT_INTERVALS[kind])
            for kind in KINDS},
        "maintenance_logging_enabled":data.get("maintenance_logging_enabled",False)}
    maintenance_options(result)
    return result

def observed_records(states,sources,now,session_chlorine=None):
    """Use the actual last-press state, never last_changed/last_reported."""
    result={}
    for kind,entity in sources.items():
        state=states.get(entity)
        value=timestamp(getattr(state,"state",None))
        if value is not None and value<=now:
            result[kind]={"timestamp":value,"source":"legacy"}
    value=timestamp(session_chlorine)
    if value is not None and value<=now:
        result=merge_records(result,{"chlorine":{"timestamp":value,"source":"session"}})
    return result

def merge_records(stored,observed):
    result={kind:dict(record) for kind,record in stored.items()}
    for kind,record in observed.items():
        if kind not in result or record["timestamp"]>result[kind]["timestamp"]:
            result[kind]=dict(record)
    return result

def decode_records(raw):
    if raw is None:
        return 0,{}
    if not isinstance(raw,dict) or set(raw)-{"revision","records","water_changes"} or not {"revision","records"}<=set(raw):
        raise ValueError("Invalid maintenance storage")
    revision,records=raw["revision"],raw["records"]
    if type(revision) is not int or revision<0 or not isinstance(records,dict) or set(records)-set(KINDS):
        raise ValueError("Invalid maintenance storage")
    for record in records.values():
        if (not isinstance(record,dict) or set(record)!={"timestamp","source"}
                or type(record["timestamp"]) not in (int,float)
                or timestamp(record["timestamp"]) is None or record["source"] not in SOURCES):
            raise ValueError("Invalid maintenance record")
    return revision,merge_records(records,{})

def record_view(records,now,intervals):
    result={}
    for kind in KINDS:
        record=records.get(kind)
        value=record["timestamp"] if record else None
        if value is None or not 0<=value<=now:
            result[kind]={"status":"unknown","days":None,"last":None,"source":None,
                          "interval_days":intervals[kind] or None}
        else:
            age=(now-value)/86400
            result[kind]={"status":"due" if intervals[kind] and age>=intervals[kind] else "recorded",
                          "days":round(age,2),"last":datetime.fromtimestamp(value,timezone.utc).isoformat(),
                          "source":record["source"],"interval_days":intervals[kind] or None}
    return result

class MaintenanceLog:
    """Independent, lazy local store; imports only on an explicit command."""
    def __init__(self,storage):
        self.storage=storage
        self.lock=asyncio.Lock()
        self.loaded=False
        self.revision=0
        self.records={}
        self.water_changes=[]
        self.uncertain=False
        self.transition=False

    async def _load(self):
        if not self.loaded:
            raw=await self.storage.async_load()
            self.revision,self.records=decode_records(raw)
            intervals=raw.get("water_changes",[]) if isinstance(raw,dict) else []
            if (not isinstance(intervals,list) or len(intervals)>32 or any(
                    not isinstance(row,list) or len(row)!=2 or type(row[0]) not in (int,float) or timestamp(row[0]) is None
                    or (row[1] is not None and (type(row[1]) not in (int,float) or timestamp(row[1]) is None or row[1]<row[0]))
                    or (row[1] is None and i!=len(intervals)-1)
                    for i,row in enumerate(intervals))):
                raise ValueError("Invalid water change history")
            self.water_changes=intervals
            self.loaded=True
            self.uncertain=False

    @property
    def water_change_active(self):
        return self.transition or self.uncertain or bool(self.water_changes and self.water_changes[-1][1] is None)

    def recent_refill(self,now):
        return bool(self.water_changes and self.water_changes[-1][1] is not None
                    and 0<=now-self.water_changes[-1][1]<=86400)

    async def load(self):
        async with self.lock:
            await self._load()

    async def snapshot(self,states,options,now,session_chlorine=None):
        sources,intervals,enabled=maintenance_options(options)
        if type(now) not in (int,float) or timestamp(now) is None:
            raise ValueError("Invalid maintenance clock")
        async with self.lock:
            await self._load()
            merged=merge_records(self.records,observed_records(states,sources,now,session_chlorine))
            return {"status":"available","revision":self.revision,"logging_enabled":enabled,
                    "pending_import":merged!=self.records,"records":record_view(merged,now,intervals),
                    "water_change_active":self.water_change_active}

    async def command(self,states,options,now,session_chlorine,command,revision,confirm,kind=None):
        sources,intervals,enabled=maintenance_options(options)
        if type(now) not in (int,float) or timestamp(now) is None or confirm is not True:
            raise ValueError("Explicit confirmation and valid clock required")
        if command not in ("import_legacy","record","begin_water_change","finish_water_change") or (command!="record" and kind is not None):
            raise ValueError("Invalid maintenance command")
        if command=="record" and (not enabled or kind not in KINDS):
            raise ValueError("Local maintenance logging is not enabled or kind is invalid")
        async with self.lock:
            await self._load()
            if type(revision) is not int or revision!=self.revision:
                raise ValueError("Stale maintenance revision")
            if any(record["timestamp"]>now for record in self.records.values()):
                raise ValueError("Stored maintenance record is in the future")
            merged=merge_records(self.records,observed_records(states,sources,now,session_chlorine))
            if command=="record":
                merged[kind]={"timestamp":now,"source":"manager"}
            changes=[list(row) for row in self.water_changes]
            if command=="begin_water_change":
                if self.water_change_active or (changes and now<changes[-1][1]):
                    raise ValueError("Water change already active or clock moved backwards")
                changes.append([now,None])
            elif command=="finish_water_change":
                if not self.water_change_active or now<changes[-1][0]:
                    raise ValueError("No active water change or clock moved backwards")
                changes[-1][1]=now
                if enabled:
                    merged["water"]={"timestamp":now,"source":"manager"}
            changes=changes[-32:]
            if merged!=self.records or changes!=self.water_changes:
                next_revision=self.revision+1
                self.transition=command in ("begin_water_change","finish_water_change")
                try:
                    await self.storage.async_save({"revision":next_revision,"records":merged,
                        **({"water_changes":changes} if changes else {})})
                except BaseException:
                    # A failed/cancelled save has unknown persistence outcome.
                    # Reload before any subsequent command.
                    self.loaded=False
                    self.uncertain=True
                    raise
                finally:
                    self.transition=False
                self.revision,self.records,self.water_changes=next_revision,merged,changes
            return {"revision":self.revision,"records":record_view(self.records,now,intervals),
                    "water_change_active":self.water_change_active}
