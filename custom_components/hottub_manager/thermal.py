"""Analytic closed-cover thermal model and isolated evening comparison."""
from dataclasses import dataclass
from math import exp, expm1, isfinite, log1p

@dataclass(frozen=True)
class ThermalModel:
    loss: float
    gain: float
    power: float

    def __post_init__(self):
        if not all(isfinite(v) and v > 0 for v in (self.loss,self.gain,self.power)):
            raise ValueError("Positive finite coefficients required")

    def temperature(self, water, ambient, hours, duty=0):
        if not all(isfinite(v) for v in (water,ambient,hours,duty)) or hours < 0 or not 0 <= duty <= 1:
            raise ValueError("Invalid thermal inputs")
        return ambient+(water-ambient)*exp(-self.loss*hours) - self.gain*duty*expm1(-self.loss*hours)/self.loss

    def late_heat(self, water, ambient, hours, target):
        coast = self.temperature(water,ambient,hours)
        if not isfinite(target):
            raise ValueError("Invalid target")
        if coast >= target:
            return 0.0, coast
        fraction = (target-coast)*self.loss/self.gain
        if fraction >= 1:
            raise ValueError("Unreachable target")
        duration = -log1p(-fraction)/self.loss
        if duration > hours:
            raise ValueError("Insufficient heating time")
        return duration, target

@dataclass(frozen=True)
class Candidate:
    cutoff: float
    evening_unheated: float
    overnight_hours: float
    topup_hours: float
    cost: float

def evening_candidates(model, water, ambient, target, cheap_price, later_price,
                       night_hours=6, later_hours=13.5, standby=28, cap=40,
                       tolerance=0.5, step=0.5):
    """Constant ambient, one later session, no events or native standby demand.
    Prices must share currency/kWh units. This is not a multi-session optimizer.
    """
    vals = (water,ambient,target,cheap_price,later_price,night_hours,later_hours,standby,cap,tolerance,step)
    if not all(isfinite(v) for v in vals) or not 0.1 <= step <= 2 or not 0 <= tolerance <= 2 or not 0 <= cheap_price or not 0 <= later_price or not 0 <= standby <= target <= cap <= 40 or min(night_hours,later_hours)<=0:
        raise ValueError("Invalid comparison inputs")
    coast = model.temperature(water,ambient,night_hours)
    # No extra heat is a candidate; it may be warmer than a requested cutoff.
    cutoffs = sorted({coast} | {standby+i*step for i in range(int((cap-standby)/step)+1)} | {cap})
    result = []
    for cutoff in cutoffs:
        if not standby <= cutoff <= cap or cutoff < coast:
            continue
        try:
            nh, actual = model.late_heat(water,ambient,night_hours,cutoff)
            later_coast = model.temperature(actual,ambient,later_hours)
            if min(coast,later_coast) < standby or later_coast > target+tolerance:
                continue
            lh,_ = model.late_heat(actual,ambient,later_hours,target)
        except ValueError:
            continue
        result.append(Candidate(actual,later_coast,nh,lh,model.power*(nh*cheap_price+lh*later_price)))
    return sorted(result,key=lambda c:(c.cost,c.cutoff))
