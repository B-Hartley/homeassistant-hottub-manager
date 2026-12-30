import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from custom_components.hottub_manager.native_schedule import NativeSchedule,native_proposal,legacy_target,compare_legacy,timing_water,heat_due,schedule_due
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.grid_inputs import GridInputs
from custom_components.hottub_manager.event_inputs import Feed
from custom_components.hottub_manager.tariff_windows import Event
from custom_components.hottub_manager.octopus_rates import Rate

class NativeScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,13,16,10,tzinfo=timezone.utc)
        start=self.now.replace(hour=19,minute=0)
        self.session=Occurrence("booking",start,start+timedelta(minutes=30),38.5)
        self.physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
            "spa_native_mode":"ready","spa_thermal_source":"packet","spa_physical_target":34,
            "spa_physical_water":None,"spa_water_report_may_be_held":True,"spa_physical_heating":False}
        self.args=dict(session=self.session,physical=self.physical,grid=GridInputs(.075,.35,"clear","clear"),
            feed=Feed(),event_down=False,paused=False,net_rate=1.8,zone="Europe/London")

    def proposal(self,now=None,**kw):
        return native_proposal(now or self.now,**(self.args|kw))

    def test_full_target_independent_of_held_or_absent_water(self):
        p=self.proposal()
        self.assertEqual((p.target,p.reason),(38.5,"planned_preheat"))
        for water in (None,28,40):
            self.assertEqual(self.proposal(physical=self.physical|{"spa_physical_water":water}),p)

    def test_single_full_target_transition_then_standby(self):
        values=[self.proposal(self.session.start-timedelta(minutes=m)).target for m in range(600,-1,-5)]
        self.assertEqual(values,sorted(values))
        self.assertEqual(values[0],28)
        self.assertEqual(values[-1],38.5)
        self.assertEqual(set(values),{28,38.5})
        self.assertEqual(self.proposal(self.session.end).target,28)

    def test_no_booking_pause_and_power_down(self):
        self.assertEqual(self.proposal(session=None).target,28)
        self.assertEqual(self.proposal(paused=True).target,28)
        self.assertEqual(self.proposal(event_down=True).target,28)
        self.assertEqual(self.proposal(grid=GridInputs(None,None,"clear","active")).target,28)
        self.assertIsNone(self.proposal(grid=GridInputs(None,None,"unknown","clear")).target)
        self.assertIsNone(self.proposal(feed=Feed(status="stale")).target)

    def test_unverified_native_thermostat_cannot_raise_target(self):
        for key,value in (("spa_status","stale_packet"),("spa_native_mode","rest"),
            ("spa_target_agreement","mismatch"),("spa_thermal_source","legacy_entity"),
            ("spa_physical_heating",None),("spa_physical_target",True)):
            with self.subTest(key=key):
                self.assertIsNone(self.proposal(physical=self.physical|{key:value}).target)

    def test_active_target_and_power_down_event(self):
        self.assertEqual(self.proposal(self.session.start).target,38.5)
        down=Event(self.now-timedelta(minutes=1),self.now+timedelta(minutes=10),"down",True)
        self.assertEqual(self.proposal(events=(down,),event_down=True).target,28)

    def test_overnight_preheat_only_for_matching_booking_date(self):
        now=self.now.replace(hour=23,minute=45)
        start=now+timedelta(hours=5)
        morning=Occurrence("morning",start,start+timedelta(minutes=30),38.5)
        self.assertGreater(self.proposal(now,session=morning).target,28)
        evening=Occurrence("evening",start+timedelta(hours=14),start+timedelta(hours=14,minutes=30),38.5)
        self.assertEqual(self.proposal(now,session=evening).target,28)

    def test_invalid_rate_or_booking_is_not_a_heating_plan(self):
        for rate in (True,.1,0,float("nan")):
            self.assertIsNone(self.proposal(net_rate=rate).target)
        self.assertIsNone(self.proposal(session=Occurrence("x",self.session.start,self.session.end,40.5)).target)

    def test_legacy_is_a_read_only_rounded_comparison(self):
        states={"sensor.old":SimpleNamespace(state="33.9",attributes={"unit_of_measurement":"°C"})}
        raw,status=legacy_target(states,"sensor.old")
        self.assertEqual((raw,status),(33.9,"reported"))
        compared,data=compare_legacy(self.proposal(),raw,status)
        self.assertEqual((compared.comparison,data["native_legacy_difference"]),("would_change",4.5))
        states["sensor.old"].state="36.0"
        raw,status=legacy_target(states,"sensor.old")
        compared,data=compare_legacy(self.proposal(),raw,status)
        self.assertEqual(data["native_legacy_difference"],2.5)
        self.assertEqual(self.proposal().target,38.5)

    def test_missing_wrong_unit_or_invalid_benchmark_never_changes_proposal(self):
        for value,unit in (("unknown","°C"),("nan","°C"),("41","°C"),("95","°F")):
            raw,status=legacy_target({"sensor.old":SimpleNamespace(state=value,attributes={"unit_of_measurement":unit})},"sensor.old")
            self.assertIsNone(raw)
            compared,data=compare_legacy(self.proposal(),raw,status)
            self.assertEqual(compared.comparison,"withheld")
            self.assertIsNone(data["native_legacy_difference"])
            self.assertEqual(self.proposal().target,38.5)

    def test_timing_uses_qualified_measurement_or_lower_estimate_not_held_value(self):
        p=self.physical|{"spa_physical_water":39,"spa_water_sampling":"flow_sample"}
        self.assertEqual(timing_water(p,{}),(28,"standby_assumption"))
        p["spa_water_report_may_be_held"]=False
        self.assertEqual(timing_water(p,{}),(38.5,"qualified_water_with_allowance"))
        p["spa_water_sampling"]="idle_report_unverified"
        lower={"cooling_estimate_status":"estimated","estimated_water_low":35.5,"estimated_water_age":600}
        self.assertEqual(timing_water(p,lower),(35.5,"provisional_cooling_lower"))
        self.assertEqual(timing_water(p,lower|{"estimated_water_age":9001}),(28,"standby_assumption"))
        self.assertEqual(timing_water(p|{"spa_status":"stale_packet"},lower),(28,"standby_assumption"))
        self.assertGreater(heat_due(self.session,1.8,35.5),heat_due(self.session,1.8,28))

    def test_commitment_survives_changing_estimates_and_grid_pause_not_booking_end(self):
        planner=NativeSchedule()
        def update(now,**kw):
            return planner.update(now,cooling={},**(self.args|kw))
        first,detail=update(self.now,physical=self.physical|{"spa_physical_water":32,
            "spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False})
        self.assertEqual(first.target,38.5)
        self.assertTrue(detail["native_schedule_committed"])
        warmer=self.physical|{"spa_physical_water":39,"spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False}
        self.assertEqual(update(self.now+timedelta(minutes=1),physical=warmer)[0].target,38.5)
        blocked,detail=update(self.now+timedelta(minutes=2),physical=warmer,event_down=True)
        self.assertEqual(blocked.target,28)
        self.assertTrue(detail["native_schedule_committed"])
        self.assertIsNone(update(self.now+timedelta(minutes=3),physical=warmer|{"spa_status":"stale_packet"})[0].target)
        self.assertEqual(update(self.now+timedelta(minutes=4),physical=warmer)[0].target,38.5)
        stopped,detail=update(self.session.end)
        self.assertEqual(stopped.target,28)
        self.assertFalse(detail["native_schedule_committed"])

    def test_changed_target_or_pause_resets_commitment(self):
        planner=NativeSchedule()
        planner.update(self.now,cooling={},**self.args)
        warm=self.physical|{"spa_physical_water":39,"spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False}
        changed=Occurrence("booking",self.session.start,self.session.end,39)
        p,detail=planner.update(self.now,cooling={},**(self.args|{"session":changed,"physical":warm}))
        self.assertEqual(p.target,28)
        self.assertFalse(detail["native_schedule_committed"])
        planner.update(self.now,cooling={},**self.args)
        p,detail=planner.update(self.now,cooling={},**(self.args|{"paused":True}))
        self.assertEqual(p.target,28)
        self.assertFalse(detail["native_schedule_committed"])

    def test_autumn_repeated_hour_uses_real_booking_boundaries(self):
        london=ZoneInfo("Europe/London")
        first=datetime(2026,10,25,1,30,tzinfo=london,fold=0)
        second=first.replace(fold=1)
        late=Occurrence("late",second.replace(minute=15),second.replace(minute=45),38.5)
        self.assertEqual(self.proposal(first,session=late,timing=38.5).target,28)
        self.assertEqual(self.proposal(second,session=late,timing=38.5).reason,"authorized_session")
        early=Occurrence("early",first.replace(minute=15),first.replace(minute=45),38.5)
        self.assertEqual(self.proposal(second,session=early,timing=38.5).target,28)

    def test_autumn_booking_commitment_is_not_shared_between_folds(self):
        london=ZoneInfo("Europe/London")
        now=datetime(2026,10,25,1,30,tzinfo=london,fold=0)
        early=Occurrence("booking",now.replace(minute=35),now.replace(minute=45),38.5)
        late=Occurrence("booking",early.start.replace(fold=1),early.end.replace(fold=1),38.5)
        planner=NativeSchedule()
        self.assertTrue(planner.update(now,cooling={},**(self.args|{"session":early}))[1]["native_schedule_committed"])
        warm=self.physical|{"spa_physical_water":39,"spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False}
        p,detail=planner.update(now,cooling={},**(self.args|{"session":late,"physical":warm}))
        self.assertEqual(p.target,28)
        self.assertFalse(detail["native_schedule_committed"])

    def test_confirmed_power_down_advances_full_target_preheat(self):
        start=self.session.start
        down=Event(start-timedelta(hours=2),start-timedelta(hours=1),"down",True)
        self.assertEqual(heat_due(self.session,2,34.5),start-timedelta(hours=2,minutes=15))
        self.assertEqual(heat_due(self.session,2,34.5,(down,)),start-timedelta(hours=3,minutes=15))
        self.assertEqual(self.proposal(start-timedelta(hours=3,minutes=16),
            net_rate=2,timing=34.5,events=(down,)).target,28)
        self.assertEqual(self.proposal(start-timedelta(hours=3,minutes=15),
            net_rate=2,timing=34.5,events=(down,)).target,38.5)
        self.assertEqual(self.proposal(start-timedelta(hours=1,minutes=30),
            net_rate=2,timing=34.5,events=(down,),event_down=True).target,28)
        self.assertEqual(self.proposal(start-timedelta(minutes=59),
            net_rate=2,timing=34.5,events=(down,)).target,38.5)

    def test_overlapping_and_chained_power_down_intervals_count_once(self):
        start=self.session.start
        a=Event(start-timedelta(hours=2),start-timedelta(hours=1),"down",True)
        b=Event(start-timedelta(hours=1,minutes=30),start-timedelta(minutes=30),"down",True)
        c=Event(start-timedelta(hours=3,minutes=30),start-timedelta(hours=3),"down",True)
        self.assertEqual(heat_due(self.session,2,34.5,(b,a,c,a)),
                         start-timedelta(hours=4,minutes=15))

    def test_unconfirmed_irrelevant_and_discount_events_do_not_advance(self):
        start=self.session.start
        events=(Event(start-timedelta(hours=2),start-timedelta(hours=1),"down",False),
                Event(start+timedelta(minutes=1),start+timedelta(hours=1),"down",True),
                Event(start-timedelta(hours=5),start-timedelta(hours=4),"down",True),
                Event(start-timedelta(hours=2),start-timedelta(hours=1),"discount",True,.05))
        self.assertEqual(heat_due(self.session,2,34.5,events),heat_due(self.session,2,34.5))

    def test_power_down_compensation_remains_bounded_and_cannot_override_grid(self):
        start=self.session.start
        down=Event(start-timedelta(hours=20),start-timedelta(hours=1),"down",True)
        self.assertEqual(heat_due(self.session,2,34.5,(down,)),start-timedelta(hours=12))
        self.assertEqual(self.proposal(start-timedelta(hours=12,minutes=1),
            net_rate=2,timing=34.5,events=(down,)).target,28)
        self.assertEqual(self.proposal(start-timedelta(hours=3),
            net_rate=2,timing=34.5,events=(down,),event_down=True).target,28)
        self.assertIsNone(self.proposal(start-timedelta(minutes=59),
            net_rate=2,timing=34.5,events=(down,),feed=Feed(status="stale")).target)

    def test_displayed_due_uses_same_event_adjustment_as_proposal(self):
        start=self.session.start
        down=Event(start-timedelta(hours=2),start-timedelta(hours=1),"down",True)
        warm=self.physical|{"spa_physical_water":35,"spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False}
        planner=NativeSchedule()
        now=start-timedelta(hours=4)
        p,detail=planner.update(now,cooling={},**(self.args|{"physical":warm,"net_rate":2,"events":(down,)}))
        self.assertEqual(p.target,28)
        self.assertEqual(detail["native_schedule_start"],start-timedelta(hours=3,minutes=15))

    def morning_case(self):
        start=datetime(2026,12,14,6,tzinfo=timezone.utc)
        session=Occurrence("morning",start,start+timedelta(minutes=30),38.5)
        cutoff=start-timedelta(minutes=30)
        begin=cutoff-timedelta(hours=6)
        rates=tuple(Rate(begin+timedelta(minutes=30*i),begin+timedelta(minutes=30*(i+1)),.066 if i<12 else .35)
                    for i in range(15))
        return session,cutoff,rates

    def test_morning_deadline_ignores_tariff_start_and_end(self):
        session,cutoff,rates=self.morning_case()
        for water,hour,minute in ((35,4,0),(36.5,4,45),(38,5,30),(28,0,30)):
            expected=session.start.replace(hour=hour,minute=minute)
            for rows,fixed in ((rates,False),((),True),((),False),
                               (tuple(Rate(r.start,r.end,.35) for r in rates),False)):
                args=dict(session=session,net_rate=2,timing=water,cheap_rate=.066,
                          rates=rows,fixed_window=fixed)
                self.assertEqual(schedule_due(session,2,water,(),"Europe/London",.066,
                                 rows,fixed_window=fixed),(expected,None))
                for at in (rates[0].start,expected-timedelta(seconds=1)):
                    self.assertEqual(self.proposal(at,**args).target,28)
                self.assertEqual(self.proposal(expected,**args).target,38.5)

    def test_cold_water_can_require_a_start_before_cheap_power(self):
        session,_,rates=self.morning_case()
        due=session.start-timedelta(hours=7,minutes=15)
        self.assertEqual(self.proposal(due,session=session,net_rate=1.5,timing=28,
                                       cheap_rate=.066,rates=rates).target,38.5)

    def test_restart_and_reprice_do_not_move_readiness(self):
        session,cutoff,rates=self.morning_case()
        physical=self.physical | dict(spa_physical_water=35.5,spa_water_sampling="flow_sample",
                                     spa_water_report_may_be_held=False)
        args=self.args | dict(session=session,net_rate=2,physical=physical,cheap_rate=.066)
        due=session.start.replace(hour=4)
        for rows in (rates,(),(Rate(due,session.start,.35),)):
            planner=NativeSchedule()
            for at in (rates[0].start,due-timedelta(seconds=1),due,cutoff):
                proposal,info=planner.update(at,cooling={},rates=rows,**args)
                self.assertEqual(info["native_schedule_start"],due)
                self.assertEqual(info["native_schedule_committed"],at>=due)
                self.assertIsNone(info["native_overnight_finish"])
                self.assertEqual(proposal.target,38.5 if at>=due else 28)

    def test_no_heat_for_wrong_date_cancel_or_pause_and_no_latch_after_gap(self):
        session,cutoff,rates=self.morning_case()
        booking=Occurrence("next",session.start.replace(hour=19),session.end.replace(hour=19),38.5)
        now=cutoff-timedelta(hours=1)
        planner=NativeSchedule()
        args=self.args|dict(session=booking,cheap_rate=.066,rates=rates,fixed_window=True)
        def run(at,**overrides):
            return planner.update(at,cooling={},**(args|overrides))[0].target
        self.assertEqual(run(now-timedelta(days=1),rates=()),28)
        self.assertEqual(run(now,session=None),28)
        self.assertEqual(run(now),28)
        self.assertEqual(run(now,paused=True),28)
        self.assertEqual(run(now,event_down=True),28)
        self.assertIsNone(run(now,grid=GridInputs(None,None,"clear","unknown")))
        self.assertEqual(run(now,rates=(),cheap_rate=None),28)
        self.assertEqual(run(now,session=None),28)
        self.assertEqual(run(now),28)
        self.assertEqual(run(cutoff+timedelta(minutes=45)),28)

    def test_london_clock_changes_preserve_elapsed_warmup_time(self):
        london=ZoneInfo("Europe/London")
        for month,day in ((3,29),(10,25)):
            start=datetime(2026,month,day,6,tzinfo=london)
            booking=Occurrence("early",start,start+timedelta(minutes=30),38.5)
            due,end=schedule_due(booking,2,28,(),"Europe/London",fixed_window=True)
            self.assertEqual(start.timestamp()-due.timestamp(),5.5*3600)
            self.assertIsNone(end)
            self.assertEqual(self.proposal(due,session=booking,net_rate=2,fixed_window=True).target,38.5)

    def test_overnight_respects_confirmed_power_down_and_current_grid(self):
        session,cutoff,rates=self.morning_case()
        down=Event(cutoff-timedelta(hours=1),cutoff-timedelta(minutes=30),"down",True)
        due,finish=schedule_due(session,2,36.5,(down,),"Europe/London",.066,rates)
        self.assertEqual(due,session.start-timedelta(hours=1,minutes=45))
        self.assertIsNone(finish)
        self.assertEqual(self.proposal(down.start,session=session,net_rate=2,timing=36.5,cheap_rate=.066,rates=rates,
                                       events=(down,),event_down=True).target,28)

    def test_final_legacy_numeric_helper_is_a_read_only_benchmark(self):
        states={"input_number.old":SimpleNamespace(state="40",attributes={"unit_of_measurement":"°C"})}
        before=self.proposal()
        value,status=legacy_target(states,"input_number.old")
        self.assertEqual((value,status),(40,"reported"))
        _,data=compare_legacy(before,value,status)
        self.assertEqual(data["native_legacy_difference"],-1.5)
        self.assertEqual(self.proposal(),before)
        states["input_number.old"].attributes["unit_of_measurement"]="°F"
        self.assertEqual(legacy_target(states,"input_number.old"),(None,"invalid_unit"))
        states["input_number.old"].attributes["unit_of_measurement"]="°C"
        states["input_number.old"].state="10"
        self.assertEqual(legacy_target(states,"input_number.old"),(None,"invalid_value"))
        for entity in ("climate.spa","switch.spa","number.spa"):
            states[entity]=SimpleNamespace(state="38.5",attributes={"unit_of_measurement":"°C"})
            self.assertEqual(legacy_target(states,entity),(None,"invalid_source"))

    def test_below_standby_physical_setpoint_can_plan_without_lowering_target_floor(self):
        physical=self.physical|{"spa_physical_target":26.5}
        self.assertEqual(self.proposal(physical=physical).target,38.5)
        p=self.proposal(physical=physical,session=None)
        self.assertEqual((p.target,p.reason),(28,"standby_restore"))
        self.assertIsNone(self.proposal(physical=physical,paused=True).target)
        self.assertIsNone(self.proposal(physical=physical,event_down=True).target)
        self.assertIsNone(self.proposal(physical=physical|{"spa_physical_target":26}).target)

    def test_intelligent_slots_do_not_extend_or_override_normal_controls(self):
        planner = NativeSchedule()
        at = self.now.replace(hour=7, minute=0)
        row = Rate(at, at+timedelta(minutes=30), .066)
        def run(instant, **changes):
            args = self.args | dict(cheap_rate=.066, rates=(row,), net_rate=2) | changes
            return planner.update(instant, cooling={}, **args)[0].target
        self.assertEqual(run(at-timedelta(seconds=1)), 28)
        self.assertEqual(run(at), 28)
        self.assertFalse(planner.started)
        self.assertEqual(run(at, rates=()), 28)
        self.assertEqual(run(at, rates=(Rate(at,row.end,.35),)), 28)
        self.assertEqual(run(at, rates=(Rate(at,row.end,.066,True),)), 28)
        self.assertEqual(run(at, rates=(row,row)), 28)
        self.assertEqual(run(at, session=None), 28)
        self.assertEqual(run(at, event_down=True), 28)
        self.assertEqual(run(at, paused=True), 28)
        self.assertEqual(run(at, session=self.morning_case()[0]), 28)
        self.assertEqual(run(row.end), 28)
        self.assertEqual(run(self.now), 38.5)

    def test_peak_fallback_rechecked_then_coasts_on_last_flow(self):
        planner = NativeSchedule()
        at = self.now.replace(hour=13, minute=39)
        warm = self.physical | dict(spa_physical_water=36.5, spa_water_sampling="flow_sample",
                                    spa_water_report_may_be_held=False, spa_physical_target=38.5)
        def run(minutes, physical, **changes):
            args = self.args | dict(net_rate=2, quiet=True, ambient=10,
                                    model={"loss": .0105, "cooling_count": 11},
                                    physical=physical) | changes
            return planner.update(at+timedelta(minutes=minutes), cooling={}, **args)
        self.assertEqual(run(0, self.physical)[0].target, 38.5)
        p, detail = run(1, warm)
        self.assertEqual(p.target, 28)
        self.assertFalse(detail["native_schedule_committed"])
        self.assertEqual(detail["native_schedule_start"], at.replace(hour=17, minute=30))
        held = self.physical | dict(spa_physical_target=28, spa_physical_water=40)
        for minute in range(2, 162):
            p, detail = run(minute, held)
            self.assertEqual(p.target, 28)
        self.assertEqual(detail["native_schedule_basis"], "last_circulation_cooling_lower")
        self.assertLess(detail["native_schedule_start"], at.replace(hour=17, minute=0))
        self.assertEqual(run(162, held, quiet=False)[0].target, 38.5)
        self.assertEqual(run(163, warm)[0].target, 38.5)

    def test_fallback_releases_even_during_discount_unless_near_deadline(self):
        warm = self.physical | dict(spa_physical_water=36.5, spa_water_sampling="flow_sample",
                                    spa_water_report_may_be_held=False)
        for at, rates, committed in (
                (self.now, (Rate(self.now,self.now+timedelta(minutes=30),.066),), False),
                (self.now.replace(hour=17,minute=10), (), True)):
            planner = NativeSchedule()
            planner.update(at, cooling={}, **self.args)
            p, detail = planner.update(at+timedelta(minutes=1), cooling={}, quiet=True, cheap_rate=.066,
                                      rates=rates, **(self.args | dict(physical=warm)))
            self.assertEqual(p.target, 38.5 if committed else 28)
            self.assertEqual(detail["native_schedule_committed"], committed)

    def test_no_cooling_memory_after_gap_or_without_learned_model(self):
        warm = self.physical | dict(spa_physical_water=36.5, spa_water_sampling="flow_sample",
                                    spa_water_report_may_be_held=False)
        for seconds, count in ((121, 10), (30, 2)):
            planner = NativeSchedule()
            planner.update(self.now, cooling={}, quiet=True, **(self.args | dict(physical=warm)))
            p, detail = planner.update(self.now+timedelta(seconds=seconds), cooling={}, quiet=True,
                                       ambient=10, model={"loss": .01, "cooling_count": count}, **self.args)
            self.assertEqual(detail["native_schedule_basis"], "standby_assumption")
            self.assertEqual(p.target, 38.5)

    def adaptive_case(self):
        return self.args | dict(net_rate=2, quiet=True, ambient=5,
            model={"loss":.0105,"gain":2.6,"cooling_count":11,"heating_count":107})

    def measured(self, water, target=38.5, **changes):
        return self.physical | dict(spa_physical_water=water, spa_physical_target=target,
            spa_water_sampling="flow_sample", spa_water_report_may_be_held=False,
            spa_physical_heating=True) | changes

    def test_qualified_start_replans_when_live_progress_is_ahead(self):
        planner = NativeSchedule()
        at = self.session.start-timedelta(hours=1,minutes=55)
        args = self.adaptive_case()
        p, info = planner.update(at,cooling={},**(args|dict(physical=self.measured(35.5,28))))
        self.assertEqual((p.target,info["native_schedule_committed"]),(38.5,True))
        self.assertEqual(info["native_schedule_revised_start"],at)
        # Normal on-time heat isn't interrupted just because one degree rose.
        p, info = planner.update(at+timedelta(minutes=10),cooling={},
                                  **(args|dict(physical=self.measured(36))))
        self.assertEqual(p.target,38.5)
        # Ten minutes later, with significant excess headroom, pause even
        # though the original preheat was based on a qualified sample.
        early = at+timedelta(minutes=25)
        p, info = planner.update(early,cooling={},**(args|dict(physical=self.measured(37.5))))
        self.assertEqual((p.target,info["native_schedule_committed"]),(28,False))
        self.assertEqual(info["native_schedule_rechecks"],1)
        self.assertGreater(info["native_schedule_revised_start"],early+timedelta(minutes=15))
        # Across the off cycle keep a conservative cooling estimate rather
        # than crediting a held sensor. Re-evaluate every observation.
        held=self.physical|dict(spa_physical_target=28,spa_physical_water=40)
        for minute in range(1,16):
            p,info=planner.update(early+timedelta(minutes=minute),cooling={},**(args|dict(physical=held)))
            self.assertEqual(p.target,28)
        self.assertEqual(info["native_schedule_current_basis"],"last_circulation_cooling_lower")
        self.assertEqual(planner.update(self.session.start-timedelta(minutes=5),cooling={},
                                  **(args|dict(physical=self.measured(38,28))))[0].target,38.5)
        self.assertEqual(planner.update(self.session.start,cooling={},**(args|dict(physical=self.measured(39))))[0].reason,
                         "authorized_session")

    def test_fallback_rechecks_are_bounded_even_after_repeated_loss_of_evidence(self):
        planner = NativeSchedule()
        args = self.adaptive_case()
        at=self.now.replace(hour=13,minute=40)
        for i in range(3):
            # Each deliberate observation gap invalidates the cooling anchor.
            start=at+timedelta(minutes=15*i)
            p,_=planner.update(start,cooling={},**(args|dict(physical=self.physical)))
            self.assertEqual(p.target,38.5)
            p,info=planner.update(start+timedelta(minutes=1),cooling={},
                              **(args|dict(physical=self.measured(37))))
            self.assertEqual(p.target,28 if i<2 else 38.5)
            self.assertEqual(info["native_schedule_rechecks"],min(i+1,2))
        # A new booking has its own independent budget.
        new=Occurrence("new",self.session.start,self.session.end,38.5)
        _,info=planner.update(at+timedelta(hours=1),cooling={},**(args|dict(session=new,physical=self.physical)))
        self.assertEqual(info["native_schedule_rechecks"],0)

    def test_replan_never_defers_on_unqualified_or_nonquiet_or_blocked_state(self):
        args=self.adaptive_case()
        at=self.now
        for changed, expected in (
            (dict(quiet=False),38.5),
            (dict(physical=self.measured(39,spa_water_report_may_be_held=True)),38.5),
            (dict(physical=self.measured(39,spa_status="stale_packet")),None),
            (dict(grid=GridInputs(None,None,"unknown","clear")),None),
            (dict(event_down=True),28),
            (dict(model={}),38.5),
        ):
            planner=NativeSchedule()
            # Commit an ordinary qualified start rather than the fallback.
            planner.update(at,cooling={},**(args|dict(physical=self.measured(32))))
            p,info=planner.update(at+timedelta(minutes=15),cooling={},
                        **(args|dict(physical=self.measured(39))|changed))
            self.assertEqual(p.target,expected)
            self.assertEqual(info["native_schedule_rechecks"],0)
            self.assertTrue(info["native_schedule_committed"])

    def test_tight_margin_only_for_learned_warm_qualified_water(self):
        args=self.adaptive_case()
        physical=self.measured(36,28)
        for changes, minutes in (
            ({},100),
            (dict(quiet=False),105),
            (dict(model={"loss":.0105,"gain":2.6,"cooling_count":2,"heating_count":107}),105),
        ):
            planner=NativeSchedule()
            _,info=planner.update(self.now,cooling={},**(args|dict(physical=physical)|changes))
            self.assertEqual(info["native_schedule_revised_start"],self.session.start-timedelta(minutes=minutes))

    def test_confirmed_downtime_can_remove_coast_headroom(self):
        args=self.adaptive_case()
        at=self.now.replace(hour=17,minute=0)
        down=Event(self.session.start-timedelta(minutes=75),self.session.start-timedelta(minutes=10),"down",True)
        planner=NativeSchedule()
        planner.update(at,cooling={},**(args|dict(physical=self.measured(32),events=(down,))))
        p,info=planner.update(at+timedelta(minutes=15),cooling={},
                             **(args|dict(physical=self.measured(38),events=(down,))))
        self.assertEqual(p.target,38.5)
        self.assertEqual(info["native_schedule_rechecks"],0)

    def test_active_booking_is_never_deferred_even_with_warm_water(self):
        planner=NativeSchedule()
        args=self.adaptive_case()
        planner.update(self.now,cooling={},**(args|dict(physical=self.physical)))
        p,info=planner.update(self.session.start,cooling={},**(args|dict(physical=self.measured(40))))
        self.assertEqual((p.target,p.reason,info["native_schedule_rechecks"]),(38.5,"authorized_session",0))


    def test_mature_calibration_uses_bounded_warm_rate_and_keeps_fallback(self):
        args=self.adaptive_case()|dict(configured_rate=2.2,validation_ok=True)
        planner=NativeSchedule()
        _,info=planner.update(self.now,cooling={},**(args|dict(physical=self.measured(36,28))))
        # (38.5 - 35.75) / 2.11825 + 5 min: roughly 83 minutes.
        expected=(38.5-35.75)/(2.6*.95-.0105*(38.5-5))*60+5
        self.assertAlmostEqual((self.session.start-info["native_schedule_revised_start"]).total_seconds()/60,expected,places=4)
        self.assertEqual(info["native_schedule_rate_basis"],"validated_warm")
        _,info=NativeSchedule().update(self.now,cooling={},**(args|dict(validation_ok=False,physical=self.measured(36,28))))
        self.assertEqual(info["native_schedule_rate_basis"],"conservative")
        self.assertEqual(info["native_schedule_preparation_minutes"],10)
        fallback=NativeSchedule()
        _,info=fallback.update(self.now,cooling={},**args)
        self.assertEqual(info["native_schedule_revised_start"],self.session.start-timedelta(hours=5,minutes=30))
        slow=args | dict(model=args["model"]|{"recovery_gain":1.5})
        _,info=NativeSchedule().update(self.now,cooling={},**(slow|dict(physical=self.measured(36,28))))
        self.assertEqual(info["native_schedule_revised_start"],self.session.start-timedelta(minutes=100))

    def test_ordinary_preheat_near_target_not_interrupted_due_to_hysteresis(self):
        args=self.adaptive_case()
        planner=NativeSchedule()
        planner.update(self.now,cooling={},**(args|dict(physical=self.measured(32))))
        p,info=planner.update(self.now+timedelta(minutes=20),cooling={},
                              **(args|dict(physical=self.measured(38))))
        self.assertEqual(p.target,38.5)
        self.assertEqual(info["native_schedule_rechecks"],0)

    def test_calibrated_evening_warmup_simulation(self):
        """Synthetic closed-cover response, not a device/thermostat guarantee."""
        start=self.session.start-timedelta(hours=2)
        for heater_gain in (2.45,2.8):
            planner=NativeSchedule()
            water=36.0
            target=28
            heating=False
            first_ready=None
            args=self.adaptive_case()|dict(net_rate=1.86,configured_rate=2.2,validation_ok=True)
            for minute in range(121):
                now=start+timedelta(minutes=minute)
                measured=self.measured(round(water*2)/2,target,spa_physical_heating=heating)
                p,info=planner.update(now,cooling={},**(args|dict(physical=measured)))
                target=p.target
                if first_ready is None and water>=38.5:
                    first_ready=now
                if now==self.session.start:
                    self.assertEqual(p.reason,"authorized_session")
                    self.assertGreaterEqual(water,38.5)
                    self.assertIsNotNone(first_ready)
                    self.assertGreaterEqual(first_ready,self.session.start-timedelta(minutes=20))
                    break
                if water>=target+.5:
                    heating=False
                elif water<target-.5:
                    heating=True
                water+=(heater_gain*heating-.0105*(water-5))/60

    def test_near_target_fallback_after_restart_does_not_defer_before_booking(self):
        args=self.adaptive_case()|dict(configured_rate=2.2,validation_ok=True)
        at=self.session.start-timedelta(minutes=75)
        planner=NativeSchedule()
        planner.update(at,cooling={},**(args|dict(physical=self.physical)))
        p,info=planner.update(at+timedelta(minutes=1),cooling={},
                              **(args|dict(physical=self.measured(38.5))))
        self.assertEqual(p.target,38.5)
        self.assertEqual(info["native_schedule_rechecks"],0)
