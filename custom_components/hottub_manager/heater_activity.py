"""Interpret Spa Client's actual heater activity across the 3.7 mode change.

Modern HVAC mode is Ready/Rest, not a heater measurement. The upstream
hvac_action is preferred for HA entity evidence; physical packets remain
authoritative wherever supported. Legacy heat/off interpretation is opt-in
at the caller and never substitutes for an explicit unknown action.
"""


def has_action(state):
    return state is not None and "hvac_action" in state.attributes


def heater_activity(state, *, allow_legacy=True):
    if state is None or state.state not in ("heat", "off", "auto"):
        return None
    if has_action(state):
        action = state.attributes.get("hvac_action")
        if action == "heating":
            return True
        if action in ("idle", "off"):
            return False
        return None
    if allow_legacy:
        return {"heat": True, "off": False}.get(state.state)
    return None
