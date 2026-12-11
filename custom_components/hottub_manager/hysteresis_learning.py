"""Bounded historical transition evidence; estimates are diagnostic only."""
from dataclasses import dataclass
from math import isfinite
from statistics import median
from .heater_activity import heater_activity, has_action

@dataclass(frozen=True)
class Observation:
    timestamp: float
    water: float
    target: float
    heating: bool

def valid(o):
    return isinstance(o,Observation) and all(type(x) in (int,float) and isfinite(x) for x in (o.timestamp,o.water,o.target)) and 20<=o.water<=42 and 28<=o.target<=40 and abs(o.target*2-round(o.target*2))<1e-8 and type(o.heating) is bool

def transitions(observations):
    """Require five minutes of observed stable setpoint before each transition.
    No gap above 90 seconds, no abrupt temperature change, no interpolation
    across unknown readings. Report observed offsets, not exact thresholds.
    """
    prev=None; stable_since=None
    for o in observations:
        if not valid(o):
            prev=None; stable_since=None
            continue
        if prev is None or not 0<o.timestamp-prev.timestamp<=90 or o.target!=prev.target or abs(o.water-prev.water)>0.5:
            stable_since=o.timestamp
        elif o.heating!=prev.heating:
            delta=o.target-o.water
            if o.timestamp-stable_since>=300 and -1<=delta<=2:
                yield o.heating,delta
            stable_since=o.timestamp
        prev=o
def summarize(starts,stops):
    starts=starts[-100:]; stops=stops[-100:]
    a=median(starts) if len(starts)>=3 else None
    b=median(stops) if len(stops)>=3 else None
    status="insufficient_evidence"
    if a is not None and b is not None:
        status="provisional" if a>b else "inconsistent"
    return {"hysteresis_start_count":len(starts),"hysteresis_stop_count":len(stops),
            "hysteresis_start_offset":a,"hysteresis_stop_offset":b,"hysteresis_status":status}

def learn(observations):
    starts=[]; stops=[]
    for heating,delta in transitions(observations):
        (starts if heating else stops).append(delta)
    return summarize(starts,stops)

class LiveTransitions:
    """Bounded rolling continuity, no replay of a pre-restart transition."""
    def __init__(self):
        self.samples=[]
        self.command_transition=None
        self.pending_change=None
    def push(self,o):
        self.command_transition=None
        if not valid(o):
            self.samples=[]
            self.pending_change=None
            return None
        prev=self.samples[-1] if self.samples else None
        if prev is None or not 0<o.timestamp-prev.timestamp<=90 or abs(o.water-prev.water)>0.5:
            self.pending_change=None
        else:
            if o.target!=prev.target:
                self.pending_change=(o.timestamp, o.target>prev.target)
            if self.pending_change is not None:
                stamp, raised=self.pending_change
                if o.timestamp-stamp>120:
                    self.pending_change=None
                elif o.heating!=prev.heating:
                    if o.heating==raised:
                        self.command_transition="start" if o.heating else "stop"
                    self.pending_change=None
        self.samples=[s for s in self.samples if 0<o.timestamp-s.timestamp<=420][-30:]+[o]
        # Count only a transition ending at the latest observation.
        if len(self.samples)<2 or self.samples[-2].heating==o.heating:
            return None
        prior=list(transitions(self.samples[:-1]))
        all_events=list(transitions(self.samples))
        return all_events[-1] if len(all_events)>len(prior) else None

def from_recorder(states):
    """Do not manufacture fresh samples from sparse Recorder state changes."""
    modern=False
    for s in states:
        # Never infer native mode as heater state after observing the new API.
        # Break switching continuity at the upgrade and in Rest/Ready-in-Rest.
        if has_action(s) and not modern:
            modern=True
            yield None
        heating=heater_activity(s,allow_legacy=not modern)
        if heating is None or (modern and s.state!="heat"):
            yield None
            continue
        try:
            yield Observation(s.last_updated.timestamp(),float(s.attributes["current_temperature"]),
                float(s.attributes["temperature"]),heating)
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            yield None

def historical_transitions(observations):
    """Provisional state-change evidence, distinct from live continuity.

    Require an observed stable target for five minutes, a preceding
    observation within 30 minutes, and a plausible switching offset.
    A missing or invalid state breaks the sequence. No synthetic samples.
    """
    prev=None
    stable_since=None
    for o in observations:
        if not valid(o):
            prev=None
            stable_since=None
            continue
        if prev is None or not 0<o.timestamp-prev.timestamp<=1800 or o.target!=prev.target or abs(o.water-prev.water)>0.5:
            stable_since=o.timestamp
        elif o.heating!=prev.heating:
            delta=o.target-o.water
            if o.timestamp-stable_since>=300 and -1<=delta<=2:
                yield o.heating,delta
            stable_since=o.timestamp
        prev=o

def historical_summary(observations):
    starts=[]; stops=[]
    for heating,delta in historical_transitions(observations):
        (starts if heating else stops).append(delta)
    return summarize(starts,stops)
