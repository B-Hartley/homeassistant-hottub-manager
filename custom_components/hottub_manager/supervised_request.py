"""Strict argument contract for the administrator-only commissioning action."""
from math import isfinite

FIELDS={"prepare":{"target"},"execute":{"token"},"prepare_local":{"target"},"execute_local":{"token"},"prepare_probe":{"target"},"execute_probe":{"token"},"cancel":set(),
        "inspect_recovery":set(),"review_recovery":{"operation","target"}}

def validate_request(command,data,confirm):
    if command not in FIELDS or set(data)!=FIELDS[command]:
        raise ValueError("Incorrect supervised command arguments")
    if command in ("execute","prepare_local","execute_local","prepare_probe","execute_probe","review_recovery") and confirm is not True:
        raise ValueError("Explicit confirmation required")
    if "target" in data:
        target=data["target"]
        if type(target) not in (int,float) or not isfinite(target) or not 28<=target<=40 or abs(target*2-round(target*2))>1e-8:
            raise ValueError("Expected a half-degree Celsius target")
    for key in ("token","operation"):
        if key in data and (not isinstance(data[key],str) or not 1<=len(data[key])<=128 or not data[key].isascii()):
            raise ValueError("Invalid "+key)


def validate_automatic_request(command,data,confirm):
    """An activation request cannot carry a target, token, actor or override."""
    if command not in ("status","start","enable","resume","resume_local","cancel") or data:
        raise ValueError("Incorrect automatic control arguments")
    if command in ("start","enable","resume","resume_local") and confirm is not True:
        raise ValueError("Explicit automatic control confirmation required")
