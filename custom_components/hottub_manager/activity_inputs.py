"""Normalize explicitly mapped HA state values; never infer unknown as off."""
from .activity import Signals

BINARY_FIELDS=("people","jets","lights","patio_motion","garage_motion",
               "conservatory_door","garage_door","circulation")

def normalize_lid(value):
    if not isinstance(value,str): return None
    value=value.lower().replace("_","").replace(" ","").replace("-","")
    return {"closed":"closed","open":"open","halfopen":"half_open"}.get(value)

def normalize_binary(value):
    return True if value=="on" else False if value=="off" else None

def read_signals(states, bindings):
    def read(key):
        entity=bindings.get(key)
        state=states.get(entity) if entity else None
        return state.state if state is not None else None
    return Signals(lid=normalize_lid(read("lid")),
                   **{key:normalize_binary(read(key)) for key in BINARY_FIELDS})
