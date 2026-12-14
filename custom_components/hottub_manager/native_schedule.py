"""Full-target native thermostat schedule with independent legacy comparison.

Only the start time uses temperature estimates. The booked setpoint is sent
as a single objective; native Ready-mode thermostat regulates the heater.
The legacy benchmark is never a control input.
"""
from math import isfinite
from datetime import datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo
from .tariff_windows import aware,tariff_at
from .shadow_control import Shadow,shadow
from .target_program import setpoint,number

PREPARATION_HOURS=.25
MAX_PREHEAT_HOURS=12
# A settled measurement can defer the worst-case fallback for at most one
# ordinary circulation interval plus margin. Keep 30 minutes of planning
# margin before the recalculated deadline. Never defer an active session.
FALLBACK_HOLD=timedelta(minutes=90)
REPLAN_MARGIN=timedelta(minutes=30)
MIN_REPLAN_LEAD=timedelta(hours=1)


def timing_water(physical,cooling):
    """Conservative planning input, explicitly not physical write evidence."""
    if (physical.get("spa_status")=="fresh_high_range"
            and physical.get("spa_target_agreement")=="match"
            and physical.get("spa_thermal_source")=="packet"
            and physical.get("spa_native_mode")=="ready"):
        measured=physical.get("spa_physical_water")
        if (physical.get("spa_water_sampling") in ("flow_sample","post_flow_report")
                and physical.get("spa_water_report_may_be_held") is False
                and number(measured,28,40)):
            return max(28,measured-.5),"qualified_water_with_allowance"
        lower=cooling.get("estimated_water_low")
        if (cooling.get("cooling_estimate_status")=="estimated"
                and number(cooling.get("estimated_water_age"),0,9000)
                and number(lower,28,40)):
            return lower,"provisional_cooling_lower"
    return 28,"standby_assumption"


def valid_booking(session):
    return (session is not None and aware(session.start) and aware(session.end)
            and session.start.timestamp()<session.end.timestamp() and setpoint(session.target)
            and isinstance(session.id,str) and bool(session.id))


def heat_due(session,net_rate,water,events=(),*,finish=None):
    """Latest bounded start allowing for confirmed unavailable heating time.

    This is a timing allowance, not a guarantee of thermal readiness. Work
    backwards through the actual UTC intervals, consuming available time
    once even if event feeds contain overlapping or duplicate events.
    """
    if (not valid_booking(session) or not number(net_rate,.1,10)
            or not number(water,28,40)):
        return None
    hours=max(0,session.target-water)/net_rate+PREPARATION_HOURS
    if hours>MAX_PREHEAT_HOURS:
        return None
    booked=session.start.astimezone(timezone.utc)
    earliest=booked-timedelta(hours=MAX_PREHEAT_HOURS)
    finish=booked if finish is None else finish.astimezone(timezone.utc)
    if not earliest<finish<=booked:
        return None
    remaining=timedelta(hours=hours)
    cursor=finish
    blocked=sorted(
        ((max(earliest,e.start.astimezone(ZoneInfo("UTC"))),
          min(finish,e.end.astimezone(ZoneInfo("UTC"))))
         for e in events if e.confirmed is True and e.kind=="down"
         and e.start.timestamp()<finish.timestamp()
         and e.end.timestamp()>earliest.timestamp()),
        key=lambda interval: interval[1],reverse=True)
    for start,end in blocked:
        if start>=cursor:
            continue
        if end<cursor:
            gap=cursor-end
            if remaining<=gap:
                return cursor-remaining
            remaining-=gap
        cursor=start
    # If the event leaves insufficient time, make best use of the bounded
    # window rather than withholding all available preheat.
    return max(earliest,cursor-remaining)


def schedule_due(session,net_rate,water,events,zone,cheap_rate=None,rates=()):
    """Prefer cheap-window completion for bookings just after its end.

    Only advance the ordinary deadline when the entire candidate preheat
    interval is covered by the selected low rate and booking time is dearer.
    This limited optimization does not change the full booked setpoint or
    assume savings or readiness when forecasts are incomplete.
    """
    ordinary=heat_due(session,net_rate,water,events)
    if ordinary is None or not rates or not number(cheap_rate,0,10) or water>=session.target:
        return ordinary,None
    tz=ZoneInfo(zone)
    local=session.start.astimezone(tz)
    finish=datetime.combine(local.date(),time(5,30),tz).astimezone(timezone.utc)
    begin=datetime.combine(local.date()-timedelta(days=1),time(23,30),tz).astimezone(timezone.utc)
    booked=session.start.astimezone(timezone.utc)
    if not timedelta(0)<booked-finish<=timedelta(hours=1):
        return ordinary,None
    candidate=heat_due(session,net_rate,water,events,finish=finish)
    if candidate is None or not begin<=candidate<finish or candidate>=ordinary:
        return ordinary,None
    booking_rates=[r.price for r in rates if r.start<=booked<r.end]
    if len(booking_rates)!=1 or not number(booking_rates[0],0,10) or booking_rates[0]<=cheap_rate:
        return ordinary,None
    cursor=candidate
    for r in sorted(rates,key=lambda r:r.start):
        if r.end<=cursor:
            continue
        if r.start>cursor or not number(r.price,0,cheap_rate):
            return ordinary,None
        cursor=r.end
        if cursor>=finish:
            return candidate,finish
    return ordinary,None


def native_proposal(now,*,session,physical,grid,feed,event_down,paused,net_rate,
                    zone,events=(),native_down_configured=False,timing=28,committed=False,
                    cheap_rate=None,rates=(),defer_preheat=False):
    """Bound full-target preheat by booking, time, native mode and grid."""
    def withheld(reason):
        return Shadow(None,reason,"withheld")
    if not aware(now) or not setpoint(physical.get("spa_physical_target")):
        return withheld("native_physical_target_unverified")
    if (physical.get("spa_native_mode")!="ready"
            or physical.get("spa_thermal_source")!="packet"):
        return withheld("native_thermostat_unverified")
    active_target=planned=None
    if session is not None and not paused:
        if not valid_booking(session):
            return withheld("native_booking_invalid")
        # Compare instants, not local wall times: repeated autumn times can
        # share a tzinfo object while representing different UTC instants.
        now_ts=now.timestamp()
        start_ts=session.start.timestamp()
        if start_ts<=now_ts<session.end.timestamp():
            active_target=session.target
        elif now_ts<start_ts:
            due,_=schedule_due(session,net_rate,timing,events,zone,cheap_rate,rates)
            if due is None and committed is not True:
                return withheld("native_preheat_unavailable")
            remaining=(start_ts-now_ts)/3600
            if remaining<=MAX_PREHEAT_HOURS:
                local=now.astimezone(ZoneInfo(zone))
                tariff=tariff_at(local,0,0,{session.start.astimezone(local.tzinfo).date()},events)
                if (not defer_preheat and tariff.allowed and tariff.preheat_eligible
                        and (committed is True or now_ts>=due.timestamp())):
                    planned=session.target
    proposal=shadow(now,physical=physical,grid=grid,feed=feed,event_down=event_down,
        paused=paused,active_target=active_target,advice={"status":"advisory"},
        water=None,session_target=None,economic_target=planned,use_blocks=True,
        native_down_configured=native_down_configured)
    if proposal.reason in ("planned_preheat","authorized_session") and type(physical.get("spa_physical_heating")) is not bool:
        return withheld("native_heater_state_unverified")
    return proposal


class NativeSchedule:
    """Latch an eligible full-target objective for this booking only.

    This is a planning commitment, not an acknowledgment or authority. It
    survives an interrupted observation or known grid constraint. A fresh
    qualified report may reverse a worst-case fallback preheat when quiet
    and at least an hour early. A bounded hold prevents immediate restart
    on the next unknown packet. Booking change, pause or end clears it.
    """
    def __init__(self):
        self.key=None
        self.started=False
        self.start_time=None
        self.basis=None
        self.overnight_finish=None
        self.fallback_hold_until=None

    def update(self,now,*,cooling,quiet=False,**kwargs):
        session=kwargs["session"]
        valid=aware(now) and valid_booking(session) and now.timestamp()<session.end.timestamp() and not kwargs["paused"]
        key=(session.id,session.start.timestamp(),session.target) if valid else None
        if key!=self.key or key is None:
            self.key=key
            self.started=False
            self.start_time=self.basis=self.overnight_finish=None
            self.fallback_hold_until=None
        water,basis=timing_water(kwargs["physical"],cooling)
        due,finish=(schedule_due(session,kwargs["net_rate"],water,kwargs.get("events",()),
                     kwargs["zone"],kwargs.get("cheap_rate"),kwargs.get("rates",()))
                    if valid else (None,None))
        # This is timing evidence only, not actuator authorization. A hold
        # can be renewed only by a qualified water report, never an idle
        # retained value or an extrapolated estimate.
        if not valid or quiet is not True or now.timestamp()>=session.start.timestamp():
            self.fallback_hold_until=None
        elif (basis=="qualified_water_with_allowance" and due is not None
                and due.timestamp()-now.timestamp()>=MIN_REPLAN_LEAD.total_seconds()):
            if self.started and self.basis=="standby_assumption":
                self.started=False
                self.start_time=self.basis=self.overnight_finish=None
            if not self.started:
                self.fallback_hold_until=min(due-REPLAN_MARGIN,
                    now.astimezone(timezone.utc)+FALLBACK_HOLD)
        if self.fallback_hold_until is not None:
            # Newer measured or estimated timing can shorten an existing
            # hold; only a qualified measurement above can extend it.
            if basis!="standby_assumption" and due is not None:
                self.fallback_hold_until=min(self.fallback_hold_until,due-REPLAN_MARGIN)
            if now.timestamp()>=self.fallback_hold_until.timestamp():
                self.fallback_hold_until=None
        defer=(not self.started and basis=="standby_assumption" and self.fallback_hold_until is not None)
        if defer:
            # Show the next re-evaluation deadline, not a promised start.
            due=max(due,self.fallback_hold_until) if due is not None else None
            basis="recent_qualified_timing_hold"
        proposal=native_proposal(now,timing=water,committed=self.started,defer_preheat=defer,**kwargs)
        if valid and proposal.reason in ("planned_preheat","authorized_session"):
            if not self.started:
                self.started=True
                self.fallback_hold_until=None
                self.start_time=now
                self.basis=basis if proposal.reason=="planned_preheat" else "active_session"
                self.overnight_finish=finish if proposal.reason=="planned_preheat" else None
        return proposal,{
            "native_schedule_start":self.start_time if self.started else due,
            "native_schedule_basis":self.basis if self.started else basis if valid else "no_booking",
            "native_schedule_committed":self.started,
            "native_fallback_hold_until":self.fallback_hold_until,
            "native_overnight_finish":self.overnight_finish if self.started else finish,
        }


def legacy_source(entity):
    """Only explicitly mapped sensor or numeric helper; never a thermostat."""
    return isinstance(entity,str) and entity.startswith(("sensor.","input_number."))


def legacy_target(states,entity):
    """Read the optional benchmark as Celsius, never assume it is a measurement."""
    if not entity:
        return None,"not_configured"
    if not legacy_source(entity):
        return None,"invalid_source"
    state=states.get(entity)
    if state is None or state.state in ("unknown","unavailable"):
        return None,"unavailable"
    if state.attributes.get("unit_of_measurement")!="°C":
        return None,"invalid_unit"
    try:
        value=float(state.state)
    except (TypeError,ValueError):
        return None,"invalid_value"
    if not isfinite(value) or not 28<=value<=40:
        return None,"invalid_value"
    return value,"reported"


def compare_legacy(proposal,value,status):
    """Compare desired half-degree setpoints; keep raw template value visible."""
    rounded=None if value is None else int(value*2+.5)/2
    delta=None if rounded is None or proposal.target is None else round(proposal.target-rounded,2)
    comparison="withheld" if delta is None else "match" if delta==0 else "would_change"
    reason=proposal.reason if value is not None else "legacy_"+status
    return Shadow(proposal.target,reason,comparison),{
        "legacy_target":value,"legacy_rounded_target":rounded,
        "legacy_target_status":status,"native_legacy_difference":delta,
        "native_legacy_comparison":comparison}
