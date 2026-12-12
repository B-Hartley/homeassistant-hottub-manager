"""Read-only physical communication diagnostics; no transport writes."""
from math import isfinite
from .spa_transport import reading

def thermal_status(physical):
    """Describe packet evidence; a numeric field is not a new probe measurement."""
    if physical.get("spa_status")!="fresh_high_range":
        return "unavailable"
    if physical.get("spa_thermal_source")!="packet":
        return "legacy_entity"
    water=physical.get("spa_physical_water")
    if type(water) not in (int,float) or not isfinite(water) or not 20<=water<=42:
        return "packet_water_unknown"
    if type(physical.get("spa_physical_heating")) is not bool:
        return "packet_heating_unknown"
    return "packet_numeric"

class LastPacketWater:
    """Display-only history; never passed into planning, learning or control."""
    def __init__(self):
        self.last=None

    def update(self,frame,now,physical):
        if (frame is None or physical.get("spa_status")!="fresh_high_range"
                or physical.get("spa_thermal_source")!="packet"):
            self.last=None
        else:
            if self.last is not None and (frame.received<self.last[1] or frame.sequence<self.last[2]):
                self.last=None
            water=physical.get("spa_physical_water")
            if type(water) in (float,int) and isfinite(water) and 20<=water<=42:
                self.last=(water,frame.received,frame.sequence)
        if self.last is None or now<self.last[1]:
            self.last=None
            return {"spa_last_reported_water":None,"spa_last_reported_water_age":None}
        return {"spa_last_reported_water":self.last[0],
                "spa_last_reported_water_age":round(now-self.last[1],1)}

def observe(frame,now,reported_target=None):
    result={"spa_status":"snapshot_unavailable","spa_packet_age":None,
            "spa_physical_target":None,"spa_target_agreement":"unknown",
            "spa_physical_water":None,"spa_physical_heating":None,"spa_thermal_source":"unavailable",
            "spa_native_mode":"unavailable","spa_physical_pump1":None,"spa_physical_pump2":None,
            "spa_thermal_status":"unavailable","spa_circulation":None,
            "spa_physical_light1":None,"spa_physical_light2":None}
    if frame is None:
        return result
    r=reading(frame,now)
    if not r.fresh:
        result["spa_status"]="stale_packet"
        return result
    result["spa_packet_age"]=round(now-frame.received,1)
    if not frame.connected:
        result["spa_status"]="disconnected"
        return result
    result["spa_physical_target"]=frame.target
    result["spa_target_agreement"]=("unknown" if reported_target is None else
        "match" if abs(frame.target-reported_target)<1e-6 else "mismatch")
    result["spa_status"]="fresh_high_range" if r.available and r.celsius else "unsupported_range_or_scale"
    if result["spa_status"]=="fresh_high_range":
        result["spa_thermal_source"]="packet" if frame.thermal_supported else "legacy_entity"
        result["spa_native_mode"]=frame.native_mode or "legacy_unknown"
        result["spa_physical_pump1"]=frame.pump1
        result["spa_physical_pump2"]=frame.pump2
        result["spa_circulation"]=frame.circulation
        result["spa_physical_light1"]=frame.light1 if type(frame.light1) is bool else None
        result["spa_physical_light2"]=frame.light2 if type(frame.light2) is bool else None
        if frame.thermal_supported:
            result["spa_physical_water"]=frame.water
            result["spa_physical_heating"]=frame.heating
    result["spa_thermal_status"]=thermal_status(result)
    return result
