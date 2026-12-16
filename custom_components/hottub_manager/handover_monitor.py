"""Read-only handover warnings; never grants authority or writes a thermostat."""
from math import isfinite

ACTIVE=frozenset(("active","grid_paused","releasing","manual_hold","source_paused","waiting_for_power_down","schedule_waiting"))
GRACE_SECONDS=120

MESSAGES={
    "no_owner": "The reviewed legacy thermostat automations are disabled and Hot Tub Manager is not reporting active control. Check the physical thermostat and command journal before resuming or restoring the legacy controller.",
    "possible_conflict": "Hot Tub Manager reports active control, but a reviewed competing writer is enabled, running or unverified. Check the actual thermostat and both controllers before proceeding.",
    "ownership_unverified": "Hot Tub Manager is not reporting active control and the reviewed legacy writer inventory is in a mixed, unavailable or unverified state. Check which controller is actually operating and inspect the physical thermostat and command journal before changing either controller.",
}


def handover_issue(health,inventory):
    """Return an issue, 'clear', or 'unverified'; no assertion of physical control."""
    if not isinstance(inventory,dict) or inventory.get("reviewed") is not True or inventory.get("valid") is not True:
        return "unverified"
    rows=inventory.get("writers")
    if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
        return "unverified"
    automations=[row for row in rows if row.get("kind")=="automation"]
    if not automations:
        return "unverified"
    if health in ACTIVE:
        return "clear" if all(row.get("clear") is True for row in rows) else "possible_conflict"
    if all(row.get("state")=="off" and type(row.get("current")) is int
           and row["current"]==0 for row in automations):
        return "no_owner"
    if all(row.get("state")=="on" for row in automations):
        return "clear"
    # A valid reviewed inventory can be incomplete at runtime. Do not
    # confuse uncertain ownership with a confirmed disabled writer.
    return "ownership_unverified"


class HandoverMonitor:
    """Debounce persistent conditions and publish only changes.

    Unknown evidence must not dismiss a previous warning. A failed service call
    can be retried by the caller without falsely marking it delivered.
    """
    def __init__(self):
        self.candidate=None
        self.since=None
        self.delivered=None
        self.last=None

    def update(self,now,health,inventory):
        if type(now) not in (float,int) or not isfinite(now):
            return None
        issue=handover_issue(health,inventory)
        if self.last is not None and (now<self.last or now-self.last>90):
            self.candidate=self.since=None
        self.last=now
        if issue=="unverified":
            self.candidate=self.since=None
            return None
        if issue!=self.candidate:
            self.candidate=issue
            self.since=now
        if issue==self.delivered:
            return None
        if issue=="clear":
            return "clear"
        if now-self.since>=GRACE_SECONDS:
            return issue
        return None

    def delivered_action(self,action):
        if action in MESSAGES or action=="clear":
            self.delivered=action
