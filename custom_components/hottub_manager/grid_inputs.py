"""Explicit local tariff inputs. Unknown never means free or clear."""
from dataclasses import dataclass
from math import isfinite

RATE_KEYS=("cheap_rate","standard_rate")
GRID_KEYS=("power_down","outage")
BINDINGS={"cheap_rate_entity":"sensor","standard_rate_entity":"sensor",
          "power_down_entity":"binary_sensor","outage_entity":"binary_sensor","event_feed_entity":"sensor",
          "octopus_current_rate":"sensor","octopus_today_rates":"event","octopus_tomorrow_rates":"event",
          "octopus_power_down_events":"event","octopus_power_up_events":"event"}

def rate(value):
    try:
        if isinstance(value,bool): return None
        v=float(value)
        return v if isfinite(v) and 0<=v<=10 else None
    except (ValueError,TypeError):
        return None

def resolve_rate(states,options,key):
    entity=options.get(key+"_entity")
    if not entity:
        return rate(options.get(key)) if options.get("fixed_rates_confirmed") else None
    state=states.get(entity)
    if state is None: return None
    unit=state.attributes.get("unit_of_measurement","")
    currency=options.get("currency","GBP")
    if unit!=currency+"/kWh" and not (currency=="GBP" and unit=="£/kWh"):
        return None
    return rate(state.state)

def grid_state(states,options,key):
    entity=options.get(key+"_entity")
    if not entity: return "not_configured"
    state=states.get(entity)
    if state is None: return "unknown"
    if key=="outage" and options.get("outage_inverted") is True:
        return {"off":"active","on":"clear"}.get(state.state,"unknown")
    return {"on":"active","off":"clear"}.get(state.state,"unknown")

@dataclass(frozen=True)
class GridInputs:
    cheap: float|None
    standard: float|None
    power_down: str
    outage: str

    @property
    def blocked(self):
        return any(v in ("active","unknown") for v in (self.power_down,self.outage))

def read_grid(states,options):
    return GridInputs(*(resolve_rate(states,options,k) for k in RATE_KEYS),
                      *(grid_state(states,options,k) for k in GRID_KEYS))
