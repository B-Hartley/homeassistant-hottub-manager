"""Convert recorder state histories into local thermal replay changes."""
from math import isfinite
from .history_import import Change
from .heater_activity import heater_activity, has_action
from .activity_inputs import normalize_lid,normalize_binary,combine_jets

def numeric(v):
    try:
        n=float(v)
        return n if isfinite(n) else None
    except (TypeError,ValueError):
        return None

def normalize(histories,bindings):
    events=[]
    for field,entity in bindings.items():
        for state in histories.get(entity,()):
            events.append((state.last_updated.timestamp(),field,state))
    events.sort(key=lambda e:e[0])
    lid=None
    jet_states={key:None for key in ('jets','jets_second') if bindings.get(key)}
    result=[]
    modern=False
    legacy_seen=False
    for ts,field,s in events:
        known=s.state not in ("unknown","unavailable")
        if field=="climate":
            boundary=has_action(s) and not modern and legacy_seen
            modern=modern or has_action(s)
            heating=heater_activity(s,allow_legacy=not modern)
            if not modern and heating is not None:
                legacy_seen=True
            # Break historical continuity across the API upgrade.
            if boundary:
                heating=None
            result.append(Change(ts,"water",numeric(s.attributes.get("current_temperature")) if known else None))
            result.append(Change(ts,"heating",heating))
        elif field=="outside":
            result.append(Change(ts,"ambient",numeric(s.state) if known and s.attributes.get("unit_of_measurement")=="°C" else None))
        else:
            if field=="lid": lid=normalize_lid(s.state)
            if field in jet_states: jet_states[field]=normalize_binary(s.state)
            jets=combine_jets(jet_states.values())
            profile=None
            if lid=="closed" and jets is False: profile="closed"
            elif lid=="half_open" and jets is False: profile="half_open_no_jets"
            elif lid=="open" and jets is False: profile="open_no_jets"
            elif lid=="open" and jets is True: profile="open_with_jets"
            result.append(Change(ts,"profile",profile))
    return result
