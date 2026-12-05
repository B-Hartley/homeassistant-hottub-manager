"""Read-only maintenance due calculation; unknown never means up to date."""
from math import isfinite

def chlorine_status(last,now,interval_days=3):
    if type(interval_days) is not int or not 1<=interval_days<=30:
        raise ValueError("Invalid reminder interval")
    if not all(type(v) in (int,float) and isfinite(v) for v in (last,now)) or not 0<=last<=now:
        return {"status":"unknown","days":None}
    age=(now-last)/86400
    return {"status":"due" if age>=interval_days else "recorded","days":round(age,2)}
