"""Allowlisted connection health, separate from physical control evidence.

The optional Spa Client getter reads its existing counters only. Never call a
transport operation here, or turn these diagnostics into a command permit.
"""
from inspect import iscoroutine, iscoroutinefunction
from math import isfinite
import re


STATUSES = frozenset(("available", "unavailable", "unsupported", "error", "invalid"))
ERROR_TYPES = frozenset((
    "OSError", "TimeoutError", "ConnectionError", "ConnectionRefusedError",
    "ConnectionResetError", "ConnectionAbortedError", "BrokenPipeError",
    "PermissionError", "gaierror", "herror",
))
DISCONNECT_REASONS = frozenset((
    "connect_error", "read_timeout", "read_eof", "read_error", "write_error",
    "write_timeout", "request_timeout", "validation_timeout", "status_timeout",
))
COUNTERS = ("attempts", "tcp_failures", "status_losses")
AGES = ("outage_seconds", "status_age_seconds")
FLAGS = ("tcp_open", "status_connected")
VERSION = re.compile(
    r"[0-9]+(?:\.[0-9]+){1,3}(?:(?:[.-](?:dev|post)[.-]?|a|b|rc)[0-9]+)?"
    r"(?:\+[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?"
)


def unavailable(status="unavailable"):
    """A missing getter must not look like zero failures or a healthy stream."""
    return {"status": status, **{key: None for key in (
        *FLAGS, *COUNTERS, *AGES, "last_tcp_error_type", "last_disconnect_reason",
        "client_version",
    )}}


def decode_connection_health(raw):
    """Validate the small cross-integration contract; drop unknown fields."""
    if not isinstance(raw, dict):
        return unavailable("invalid")
    if not all(type(raw.get(key)) is bool for key in FLAGS):
        return unavailable("invalid")
    if not all(type(raw.get(key)) is int and 0 <= raw[key] <= 2**53-1 for key in COUNTERS):
        return unavailable("invalid")
    if not all(raw.get(key) is None or (
        type(raw[key]) in (int, float) and 0 <= raw[key] <= 2**53-1 and isfinite(raw[key])
    ) for key in AGES):
        return unavailable("invalid")
    result = unavailable("available")
    result.update({key: raw[key] for key in (*FLAGS, *COUNTERS)})
    result.update({key: round(raw[key], 1) if raw.get(key) is not None else None for key in AGES})
    error = raw.get("last_tcp_error_type")
    result["last_tcp_error_type"] = error if isinstance(error, str) and error in ERROR_TYPES else None
    reason = raw.get("last_disconnect_reason")
    result["last_disconnect_reason"] = reason if isinstance(reason, str) and reason in DISCONNECT_REASONS else None
    version = raw.get("client_version")
    if isinstance(version, str) and len(version) <= 64 and VERSION.fullmatch(version):
        result["client_version"] = version
    return result


def read_connection_health(client):
    """Read a synchronous optional getter without affecting frame continuity."""
    if client is None:
        return unavailable()
    try:
        getter = getattr(client, "get_connection_diagnostics", None)
        if not callable(getter):
            return unavailable("unsupported")
        if iscoroutinefunction(getter):
            return unavailable("invalid")
        raw = getter()
        if iscoroutine(raw):
            raw.close()
            return unavailable("invalid")
        return decode_connection_health(raw)
    except Exception:
        # Optional diagnostics must neither stop observation nor expose a raw
        # exception (which can contain the gateway address or other details).
        return unavailable("error")


def telemetry_connection_health(raw):
    """Revalidate coordinator data before serializing the planner snapshot."""
    if not isinstance(raw, dict):
        return unavailable()
    status = raw.get("status")
    if status == "available":
        return decode_connection_health(raw)
    return unavailable(status if isinstance(status, str) and status in STATUSES else "invalid")
