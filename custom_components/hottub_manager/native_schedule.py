"""Full-target native thermostat schedule with independent legacy comparison.

Only the start time uses temperature estimates. The booked setpoint is sent
as a single objective; native Ready-mode thermostat regulates the heater.
The legacy benchmark is never a control input.
"""
from math import exp, isfinite
from datetime import timedelta,timezone
from zoneinfo import ZoneInfo
from .tariff_windows import aware,tariff_at
from .shadow_control import Shadow,shadow
from .target_program import setpoint,number,native_baseline

PREPARATION_HOURS=.25
QUALIFIED_PREPARATION_HOURS=10/60
CALIBRATED_PREPARATION_HOURS=5/60
MAX_PREHEAT_HOURS=12
MIN_COAST_MINUTES=15
MIN_HEATING_MINUTES=10
MAX_RECHECKS=2
QUALIFIED="qualified_water_with_allowance"
COAST_BASES=(QUALIFIED,"last_circulation_cooling_lower","provisional_cooling_lower")
CALIBRATED_BASES=(QUALIFIED,"last_circulation_cooling_lower")


def timing_water(physical,cooling,*,calibrated=False):
    """Conservative planning input, explicitly not physical write evidence."""
    if (physical.get("spa_status")=="fresh_high_range"
            and physical.get("spa_target_agreement")=="match"
            and physical.get("spa_thermal_source")=="packet"
            and physical.get("spa_native_mode")=="ready"):
        measured=physical.get("spa_physical_water")
        if (physical.get("spa_water_sampling") in ("flow_sample","post_flow_report")
                and physical.get("spa_water_report_may_be_held") is False
                and number(measured,5,40)):
            return max(5,measured-(.25 if calibrated and measured>=30 else .5)),QUALIFIED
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


def heat_due(session,net_rate,water,events=(),*,finish=None,preparation_hours=PREPARATION_HOURS):
    """Latest bounded start allowing for confirmed unavailable heating time.

    This is a timing allowance, not a guarantee of thermal readiness. Work
    backwards through the actual UTC intervals, consuming available time
    once even if event feeds contain overlapping or duplicate events.
    """
    if (not valid_booking(session) or not number(net_rate,.1,10)
            or not number(water,5,40) or not number(preparation_hours,0,1)):
        return None
    hours=max(0,session.target-water)/net_rate+preparation_hours
    if hours>MAX_PREHEAT_HOURS:
        if water>=28:
            return None
        hours=MAX_PREHEAT_HOURS
    booked=session.start.astimezone(timezone.utc)
    finish=booked if finish is None else finish.astimezone(timezone.utc)
    # Each heating phase has its own deadline. A distant evening booking
    # must not shorten the preceding off-peak window.
    earliest=finish-timedelta(hours=MAX_PREHEAT_HOURS)
    if finish>booked:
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


def schedule_due(session, net_rate, water, events, zone, cheap_rate=None, rates=(),
                 *, now=None, fixed_window=False, preparation_hours=PREPARATION_HOURS):
    """Plan from the booking alone. Keep the existing caller and card contract.

    A low import price does not imply a heat deficit. Only confirmed
    downtime can bring the thermal deadline forward.
    """
    return heat_due(session, net_rate, water, events, preparation_hours=preparation_hours), None


def native_proposal(now,*,session,physical,grid,feed,event_down,paused,net_rate,
                    zone,events=(),native_down_configured=False,timing=28,committed=False,
                    cheap_rate=None,rates=(),fixed_window=False,commit_until=None,
                    preparation_hours=PREPARATION_HOURS):
    """Bound full-target preheat by booking, time, native mode and grid."""
    def withheld(reason):
        return Shadow(None,reason,"withheld")
    if not aware(now) or not native_baseline(physical.get("spa_physical_target")):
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
            due,_=schedule_due(session,net_rate,timing,events,zone,cheap_rate,rates,
                                    now=now,fixed_window=fixed_window,preparation_hours=preparation_hours)
            if due is None and committed is not True:
                return withheld("native_preheat_unavailable")
            remaining=(start_ts-now_ts)/3600
            if remaining<=MAX_PREHEAT_HOURS:
                local=now.astimezone(ZoneInfo(zone))
                tariff=tariff_at(local,0,0,{session.start.astimezone(local.tzinfo).date()},events)
                if tariff.allowed and tariff.preheat_eligible and (committed is True or now_ts>=due.timestamp()):
                    planned=session.target
    proposal=shadow(now,physical=physical,grid=grid,feed=feed,event_down=event_down,
        paused=paused,active_target=active_target,advice={"status":"advisory"},
        water=None,session_target=None,economic_target=planned,use_blocks=True,
        native_down_configured=native_down_configured)
    if physical["spa_physical_target"]<28 and proposal.target==28:
        if proposal.reason!="standby":
            return withheld("native_already_below_standby")
        proposal=Shadow(28,"standby_restore","would_change")
    if proposal.reason in ("planned_preheat","authorized_session","standby_restore") and type(physical.get("spa_physical_heating")) is not bool:
        return withheld("native_heater_state_unverified")
    return proposal


class PlanningWater:
    """Short-lived planning memory independent of the display/learning estimator.

    A thermostat change can stop circulation immediately. Keep the last
    mixed reading across that transition, never re-anchor on held packets.
    """
    def __init__(self):
        self.anchor = None

    def update(self, now, physical, cooling, ambient, model, quiet, *, calibrated=False):
        water, basis = timing_water(physical, cooling, calibrated=calibrated)
        if (not aware(now) or not quiet or physical.get("spa_status") != "fresh_high_range"
                or physical.get("spa_target_agreement") != "match"
                or physical.get("spa_thermal_source") != "packet"
                or physical.get("spa_native_mode") != "ready"):
            self.anchor = None
            return water, basis
        stamp = now.timestamp()
        if basis == "qualified_water_with_allowance":
            self.anchor = stamp, stamp, water
        elif self.anchor is not None:
            start, previous, lower = self.anchor
            loss = model.get("loss")
            count = model.get("cooling_count")
            if (not 0 <= stamp - previous <= 120 or stamp - start > 12 * 3600
                    or not number(ambient, -30, 45) or not number(loss, .0001, .2)
                    or type(count) is not int or count < 3):
                self.anchor = None
            else:
                # Never credit unmeasured heat. Allow 50% extra cooling
                # or 0.25 C/h extra, mirroring the short-term estimator.
                hours = (stamp - previous) / 3600
                lower = conservative_coast(lower, ambient, loss, hours)
                if basis == "provisional_cooling_lower":
                    lower = min(lower, water)
                self.anchor = start, stamp, lower
                if basis == "standby_assumption" and lower > 28:
                    return lower, "last_circulation_cooling_lower"
        return water, basis


def learned_closed_model(model, ambient):
    """Require independent normal heating and cooling evidence for tighter timing."""
    return (number(ambient,-30,45) and number(model.get("loss"),.0001,.2)
            and number(model.get("gain"),.1,10)
            and all(type(model.get(k)) is int and model[k]>=3
                    for k in ("cooling_count","heating_count")))


def calibrated_rate(model,ambient,target,configured,conservative):
    """Tighten only ordinary warm-water timing with substantial closed-cover evidence.

    The native configured rate remains the ceiling. A separately measured slow
    recovery is never ignored. The ordinary 15% allowance remains in the
    fallback and advisory forecast; 5% is reserved for a well learned warm path.
    """
    if (not learned_closed_model(model,ambient) or model["heating_count"]<10
            or model["cooling_count"]<5 or not number(configured,.1,10)
            or not number(conservative,.1,10) or not setpoint(target)):
        return None
    gross=model["gain"]*.95
    recovery=model.get("recovery_gain")
    if number(recovery,.1,10):
        gross=min(gross,recovery)
    net=min(configured,gross-model["loss"]*max(0,target-ambient))
    return net if net>=conservative else None


def conservative_coast(water, ambient, loss, hours):
    """The same extra heat-loss allowance used by PlanningWater."""
    drop=max(0,water-ambient)*(1-exp(-loss*hours))
    return water-drop-max(.5*drop,.25*hours)


class NativeSchedule:
    """Replan a booking as verified circulation reveals excess heating time.

    A commitment is not authorization. Keep it across uncertain observations
    and grid pauses, but permit a bounded return to standby when fresh
    closed-cover water and learned cooling show a useful, safe coast interval.
    Never defer an active booking. Restart still computes a fresh plan.
    """
    def __init__(self):
        self.planning_water = PlanningWater()
        self.rechecks = 0
        self.key=None
        self.started=False
        self.start_time=None
        self.basis=None

    def update(self,now,*,cooling,ambient=None,model=None,quiet=False,configured_rate=None,validation_ok=False,**kwargs):
        session=kwargs["session"]
        valid=aware(now) and valid_booking(session) and now.timestamp()<session.end.timestamp() and not kwargs["paused"]
        key=(session.id,session.start.timestamp(),session.target) if valid else None
        if key!=self.key or key is None:
            self.rechecks = 0
            self.key=key
            self.started=False
            self.start_time=self.basis=None
        model = model or {}
        rate=(calibrated_rate(model,ambient,session.target,configured_rate,kwargs["net_rate"])
              if valid and quiet and validation_ok is True else None)
        water,basis=self.planning_water.update(
            now, kwargs["physical"], cooling, ambient, model, quiet and not kwargs["paused"],
            calibrated=rate is not None)
        learned=quiet and learned_closed_model(model,ambient) and water>=28
        calibrated=learned and rate is not None and water>=29.75 and basis in CALIBRATED_BASES
        # Use the shorter margin only for qualified water or conservative cooling
        # estimates; a bare held/unknown packet retains the original margin.
        preparation=(CALIBRATED_PREPARATION_HOURS if calibrated else
                     QUALIFIED_PREPARATION_HOURS if learned and basis in COAST_BASES else PREPARATION_HOURS)
        net_rate=rate if calibrated else kwargs["net_rate"]
        events=kwargs.get("events", ())
        due=heat_due(session,net_rate,water,events,preparation_hours=preparation) if valid else None
        args=dict(kwargs,timing=water,net_rate=net_rate,preparation_hours=preparation)
        proposal=native_proposal(now,committed=self.started,**args)
        if (valid and self.started and self.rechecks<MAX_RECHECKS and quiet
                and basis==QUALIFIED and water>=28 and proposal.reason=="planned_preheat"
                and now.timestamp()<session.start.timestamp() and due is not None):
            # First recheck a fallback start promptly after circulation. For
            # other starts, wait for a useful heating interval. A new coast
            # must remain worthwhile even allowing for heat lost during it.
            fallback=self.basis=="standby_assumption"
            # Once a genuine preheat is close to target, let the thermostat
            # finish; a new call for heat may not overcome native hysteresis.
            # A fallback can still be cancelled while far from the booked time.
            if learned:
                coast_water=conservative_coast(water,ambient,model["loss"],MIN_COAST_MINUTES/60)-.25
                coast_due=heat_due(session,net_rate,coast_water,events,
                                   preparation_hours=preparation)
                slack=(coast_due is not None and
                       coast_due.timestamp()-now.timestamp()>=MIN_COAST_MINUTES*60)
            else:
                # Retain the original one-off fallback correction before a
                # cooling model is learned; never relax ordinary commitments.
                slack=fallback and self.rechecks==0 and due.timestamp()-now.timestamp()>=1800
            enough_run=fallback or (self.start_time is not None and
                       now.timestamp()-self.start_time.timestamp()>=MIN_HEATING_MINUTES*60)
            near_target=kwargs["physical"].get("spa_physical_water",0)>session.target-1
            far_away=session.start.timestamp()-now.timestamp()>=90*60
            if slack and enough_run and (not near_target or (fallback and far_away)):
                standby=native_proposal(now,committed=False,**args)
                if standby.reason=="standby" and standby.target==28:
                    self.rechecks+=1
                    self.started=False
                    self.start_time=self.basis=None
                    proposal=standby
        if valid and proposal.reason in ("planned_preheat","authorized_session"):
            if not self.started:
                self.started=True
                self.start_time=now
                self.basis=basis if proposal.reason=="planned_preheat" else "active_session"
        return proposal,{
            "native_schedule_start":self.start_time if self.started else due,
            "native_schedule_basis":self.basis if self.started else basis if valid else "no_booking",
            "native_schedule_revised_start":due,
            "native_schedule_current_basis":basis if valid else "no_booking",
            "native_schedule_rechecks":self.rechecks,
            "native_schedule_net_rate":net_rate if valid else None,
            "native_schedule_preparation_minutes":preparation*60 if valid else None,
            "native_schedule_rate_basis":"validated_warm" if calibrated else "conservative" if valid else "no_booking",
            "native_schedule_committed":self.started,
            "native_overnight_finish":None,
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
