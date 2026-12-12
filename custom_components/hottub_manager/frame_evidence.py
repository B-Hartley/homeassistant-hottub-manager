"""Opt-in atomic source-frame evidence, not HA publication time.

Each JSON sensor state carries one complete source sample. Do not combine an
updated timestamp attribute with a possibly older MQTT state callback.
"""
import json
from math import isfinite
from .activity_inputs import normalize_binary,normalize_lid

ROLES={"people":"occupancy","lid":"classification"}

def read_packet_sample(states,entity,role,reference,now,max_age=90):
    """Keep the exact source time alongside the public freshness result."""
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return None,"unavailable",None,None
    try:
        if not isinstance(state.state,str) or len(state.state)>255:
            raise ValueError()
        raw=json.loads(state.state)
        if (not isinstance(raw,dict) or set(raw)!={"v","kind","at","value"}
                or type(raw["v"]) is not int or raw["v"]!=1 or raw["kind"]!=ROLES[role]
                or type(raw["at"]) not in (int,float) or not isfinite(raw["at"]) or raw["at"]<=0
                or not isinstance(raw["value"],str)):
            raise ValueError()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError()
        age=now.timestamp()-raw["at"]
        if age<0:
            return None,"future_source_timestamp",age,None
        if age>max_age:
            return None,"stale_source_timestamp",age,None
        normalize=normalize_binary if role=="people" else normalize_lid
        value=normalize(raw["value"])
        if value is None:
            return None,"source_unverified",age,None
        base=states.get(reference) if reference else None
        expected=normalize(base.state) if base is not None else None
        if expected is None:
            return None,"reference_unavailable",age,None
        if expected!=value:
            return None,"source_disagrees",age,None
        return raw["value"],"fresh",age,raw["at"]
    except (TypeError,ValueError,KeyError,OverflowError):
        return None,"invalid_frame_evidence",None,None

def read_packet(states,entity,role,reference,now,max_age=90):
    return read_packet_sample(states,entity,role,reference,now,max_age)[:3]
