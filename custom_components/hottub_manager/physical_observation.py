"""Read-only physical communication diagnostics; no transport writes."""
from .spa_transport import reading

def observe(frame,now,reported_target=None):
    result={"spa_status":"snapshot_unavailable","spa_packet_age":None,
            "spa_physical_target":None,"spa_target_agreement":"unknown",
            "spa_physical_water":None,"spa_physical_heating":None,"spa_thermal_source":"unavailable",
            "spa_native_mode":"unavailable","spa_physical_pump1":None,"spa_physical_pump2":None}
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
        if frame.thermal_supported:
            result["spa_physical_water"]=frame.water
            result["spa_physical_heating"]=frame.heating
    return result
