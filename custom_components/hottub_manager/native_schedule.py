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
from .target_program import setpoint,number,native_baseline

PREPARATION_HOURS=.25
MAX_PREHEAT_HOURS=12


def timing_water(physical,cooling):
    """Conservative planning input, explicitly not physical write evidence."""
    if (physical.get("spa_status")=="fresh_high_range"
            and physical.get("spa_target_agreement")=="match"
            and physical.get("spa_thermal_source")=="packet"
            and physical.get("spa_native_mode")=="ready"):
        measured=physical.get("spa_physical_water")
        if (physical.get("spa_water_sampling") in ("flow_sample","post_flow_report")
                and physical.get("spa_water_report_may_be_held") is False
                and number(measured,5,40)):
            return max(5,measured-.5),"qualified_water_with_allowance"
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
            or not number(water,5,40)):
        return None
    hours=max(0,session.target-water)/net_rate+PREPARATION_HOURS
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


def cheap_windows(begin, finish, cheap_rate, rates, fixed_window):
    """Return contiguous low-price periods, clipped to the booked night.

    Only an explicitly repeating or confirmed two-rate tariff can use the
    local clock when prices are missing. Published high prices take priority.
    """
    if not rates:
        return [(begin, finish)] if fixed_window else []
    if not number(cheap_rate, 0, 10):
        return []
    windows = []
    last_end = begin
    for row in sorted(rates, key=lambda row: row.start):
        start = max(begin, row.start)
        end = min(finish, row.end)
        if start >= end:
            continue
        if last_end > start:
            return []  # Ambiguous price coverage.
        last_end = end
        if not number(row.price, 0, cheap_rate):
            continue
        if windows and windows[-1][1] == start:
            windows[-1] = windows[-1][0], end
        else:
            windows.append((start, end))
    return windows


def schedule_due(session, net_rate, water, events, zone, cheap_rate=None, rates=(),
                 *, now=None, fixed_window=False):
    """Store heat for the first booking on the local date the night ends.

    Use as much of the cheap window as needed, even if it cannot cover
    the whole shortfall. Outside it, return the ordinary booking deadline.
    """
    ordinary = heat_due(session, net_rate, water, events)
    if ordinary is None or water >= session.target:
        return ordinary, None
    tz = ZoneInfo(zone)
    day = session.start.astimezone(tz).date()
    finish = datetime.combine(day, time(5, 30), tz).astimezone(timezone.utc)
    begin = datetime.combine(day - timedelta(days=1), time(23, 30), tz).astimezone(timezone.utc)
    if session.start.timestamp() <= finish.timestamp() or ordinary < begin:
        return ordinary, None
    if now is not None:
        begin = max(begin, now.astimezone(timezone.utc))
    if begin >= finish:
        return ordinary, None

    windows = cheap_windows(begin, finish, cheap_rate, rates, fixed_window)
    # Start at the first available cheap instant. Recheck prices and
    # Power Down on every observation, including after any interruption.
    if windows and windows[0][0] < ordinary:
        return windows[0]
    return ordinary, None


def daytime_discount(now, session, zone, cheap_rate, rates):
    """Use only a published current import interval for today's booking."""
    local = now.astimezone(ZoneInfo(zone))
    if (not time(5, 30) <= local.time() < time(23, 30)
            or local.date() != session.start.astimezone(local.tzinfo).date()
            or not number(cheap_rate, 0, 10)):
        return False
    instant = now.astimezone(timezone.utc)
    active = [row for row in rates if row.start <= instant < row.end]
    return (len(active) == 1 and not active[0].projected
            and number(active[0].price, 0, cheap_rate))


def native_proposal(now,*,session,physical,grid,feed,event_down,paused,net_rate,
                    zone,events=(),native_down_configured=False,timing=28,committed=False,
                    cheap_rate=None,rates=(),fixed_window=False,commit_until=None):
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
            due,finish=schedule_due(session,net_rate,timing,events,zone,cheap_rate,rates,
                                    now=now,fixed_window=fixed_window)
            if due is None and committed is not True:
                return withheld("native_preheat_unavailable")
            remaining=(start_ts-now_ts)/3600
            overnight = finish is not None or (committed and commit_until is not None
                                                and now_ts < commit_until.timestamp())
            discount = (timing < session.target and
                        daytime_discount(now, session, zone, cheap_rate, rates))
            if remaining<=MAX_PREHEAT_HOURS or overnight or discount:
                local=now.astimezone(ZoneInfo(zone))
                tariff=tariff_at(local,0,0,{session.start.astimezone(local.tzinfo).date()},events)
                if tariff.allowed and tariff.preheat_eligible and (committed is True or discount or now_ts>=due.timestamp()):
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


class NativeSchedule:
    """Latch an eligible full-target objective for this booking only.

    This is a planning commitment, not an acknowledgment or authority. It
    survives an interrupted observation or known grid constraint, but a
    changed booking, pause or end clears it. Overnight demand expires at
    the cheap period boundary. Restart always computes a fresh plan.
    """
    def __init__(self):
        self.key=None
        self.started=False
        self.start_time=None
        self.basis=None
        self.overnight_finish=None

    def update(self,now,*,cooling,**kwargs):
        session=kwargs["session"]
        valid=aware(now) and valid_booking(session) and now.timestamp()<session.end.timestamp() and not kwargs["paused"]
        key=(session.id,session.start.timestamp(),session.target) if valid else None
        expired = False
        if valid and self.overnight_finish is not None:
            # Re-evaluate on the first fresh observation after an outage.
            # A newly published price increase also ends the cheap phase.
            rates = kwargs.get("rates", ())
            cheap = kwargs.get("cheap_rate")
            expired = now.timestamp() >= self.overnight_finish.timestamp()
            if rates and not expired:
                instant = now.astimezone(timezone.utc)
                windows = cheap_windows(instant, self.overnight_finish, cheap, rates, False)
                expired = not windows or windows[0][0] != instant
            elif cheap is None and not kwargs.get("fixed_window", False):
                expired = True
        if key!=self.key or key is None or expired:
            self.key=key
            self.started=False
            self.start_time=self.basis=self.overnight_finish=None
        water,basis=timing_water(kwargs["physical"],cooling)
        due,finish=(schedule_due(session,kwargs["net_rate"],water,kwargs.get("events",()),
                     kwargs["zone"],kwargs.get("cheap_rate"),kwargs.get("rates",()),
                     now=now, fixed_window=kwargs.get("fixed_window",False))
                    if valid else (None,None))
        proposal=native_proposal(now,timing=water,committed=self.started,
                                commit_until=self.overnight_finish,**kwargs)
        if valid and proposal.reason in ("planned_preheat","authorized_session"):
            # An extra Intelligent slot must never latch into peak time.
            if (not self.started and due is not None and now.timestamp() < due.timestamp()
                    and proposal.reason == "planned_preheat"):
                return proposal, {"native_schedule_start": now,
                    "native_schedule_basis": "daytime_discount",
                    "native_schedule_committed": False, "native_overnight_finish": None}
            if not self.started:
                self.started=True
                self.start_time=now
                self.basis=basis if proposal.reason=="planned_preheat" else "active_session"
                self.overnight_finish=finish if proposal.reason=="planned_preheat" else None
        return proposal,{
            "native_schedule_start":self.start_time if self.started else due,
            "native_schedule_basis":self.basis if self.started else basis if valid else "no_booking",
            "native_schedule_committed":self.started,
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
