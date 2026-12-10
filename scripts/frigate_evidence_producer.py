"""Source-side helpers copied into the explicitly selected Frigate checkout.

The patch generator supplies the exact camera, zone and lid model names.
This code is not imported by Home Assistant. No frames or object identities
are published. Detection confidence and configured zones stay authoritative.
"""
from math import isfinite

MAX_SOURCE_DELAY=15
MAX_CLASSIFICATION_GAP=45
OCCUPANCY_HEARTBEAT=10

def valid_frame(at,now):
    return (type(at) in (int,float) and type(now) in (int,float)
            and isfinite(at) and isfinite(now) and at>0 and 0<=now-at<=MAX_SOURCE_DELAY)

def packet(kind,at,value):
    return {"v":1,"kind":kind,"at":at,"value":value}

class ClassificationEvidence:
    def __init__(self):
        self.history={}

    def reset(self):
        self.history.clear()

    def observe(self,camera,at,label,score,threshold,now):
        if not valid_frame(at,now):
            self.history.pop(camera,None)
            return None
        prior=self.history.get(camera)
        if prior is not None and at<=prior[0]:
            # Duplicate or out-of-order frames cannot advance a streak.
            self.history.pop(camera,None)
            return None
        if (not isinstance(label,str) or not label or len(label)>64
                or type(score) not in (int,float) or not isfinite(score)
                or type(threshold) not in (int,float) or not isfinite(threshold)
                or not 0<=threshold<=score<=1):
            self.history.pop(camera,None)
            return packet("classification",at,"unknown")
        count=1
        if prior is not None and prior[1]==label and 0<at-prior[0]<=MAX_CLASSIFICATION_GAP:
            count=min(3,prior[2]+1)
        self.history[camera]=(at,label,count)
        return packet("classification",at,label if count>=3 else "unknown")

def occupancy_value(objects,zone,enabled):
    if enabled is not True or not isinstance(objects,list):
        return "unknown"
    candidate=False
    for obj in objects:
        if not isinstance(obj,dict) or not isinstance(obj.get("label"),str):
            return "unknown"
        if obj["label"]!="person":
            continue
        candidate=True
        zones=obj.get("current_zones")
        if (obj.get("false_positive") is False and obj.get("end_time") is None
                and isinstance(zones,list) and zone in zones):
            # Includes stationary tracked people.
            return "on"
    # A candidate anywhere in the selected camera may be approaching the
    # zone, awaiting inertia/loitering verification, or ambiguous. Do not
    # affirm absence in those cases.
    return "unknown" if candidate else "off"

class OccupancyEvidence:
    def __init__(self):
        self.last=None

    def observe(self,at,objects,zone,enabled,now):
        if not valid_frame(at,now):
            self.last=None
            return None
        value=occupancy_value(objects,zone,enabled)
        prior=self.last
        if prior is not None and at<=prior[0]:
            self.last=None
            return None
        if prior is not None and value==prior[1] and at-prior[0]<OCCUPANCY_HEARTBEAT:
            return None
        self.last=(at,value)
        return packet("occupancy",at,value)
