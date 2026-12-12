"""Resolve a human-entered local booking time on the Home Assistant server.

Browser timezone is irrelevant. Ambiguous or nonexistent daylight-saving
times must be rejected, not silently mapped to a different instant.
"""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import re

def local_booking_time(value,zone):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}",value):
        raise ValueError("Choose a date and time in the home timezone")
    local=datetime.fromisoformat(value)
    tz=ZoneInfo(zone)
    instants=set()
    for fold in (0,1):
        candidate=local.replace(tzinfo=tz,fold=fold).astimezone(timezone.utc)
        if candidate.astimezone(tz).replace(tzinfo=None)==local:
            instants.add(candidate)
    if len(instants)!=1:
        raise ValueError("Choose an unambiguous existing local time (daylight-saving change)")
    return instants.pop()
