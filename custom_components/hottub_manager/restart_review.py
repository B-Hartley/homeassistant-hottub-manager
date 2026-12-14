"""Persistent proof of a prior native acceptance, not permission to write.

Only a fresh explicitly confirmed acceptance of an acknowledged setpoint may use this record.
Store a digest of configuration rather than copying local credentials.
"""
import hashlib
import json
from .source_config import runtime_options
from .target_program import setpoint


def review_record(actor,source,data,options):
    if (not isinstance(actor,str) or not actor.strip()
            or not isinstance(source,str) or len(source)!=64
            or any(c not in "0123456789abcdef" for c in source)
            or options.get("control_strategy")!="native"):
        raise ValueError("Invalid native review identity")
    payload=json.dumps({"data":dict(data),"options":runtime_options(options)},
                       sort_keys=True,separators=(",",":"),allow_nan=False)
    return {"version":1,"actor":actor,"source":source,
            "configuration":hashlib.sha256(payload.encode()).hexdigest()}


def matches_review(record,actor,source,data,options):
    try:
        return (type(record) is dict and type(record.get("version")) is int
                and record==review_record(actor,source,data,options))
    except (TypeError,ValueError,OverflowError):
        return False


def acknowledged_setpoint(record,source):
    """Validate historical acknowledgement, never infer current state from it."""
    return (isinstance(record,dict) and isinstance(source,str) and bool(source)
            and record.get("source")==source and setpoint(record.get("target"))
            and isinstance(record.get("operation"),str) and bool(record["operation"]))
