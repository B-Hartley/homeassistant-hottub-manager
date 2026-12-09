import unittest
from custom_components.hottub_manager.history_import import Change,replay
from custom_components.hottub_manager.tariff_plan import Interval,optimize
from custom_components.hottub_manager.thermal import ThermalModel

class HistoryTests(unittest.TestCase):
    def test_replay(self):
        # A realistic gradual cooling episode, with fresh source readings.
        events=[]
        for t in range(0,14401,300):
            events.extend([Change(t,"water",38-t/14400),Change(t,"ambient",10),
                           Change(t,"heating",False),Change(t,"profile","closed")])
        episodes=replay(events,0,14400,{k:1000 for k in ("water","ambient","heating","profile")})
        self.assertEqual(len(episodes),1)
        self.assertAlmostEqual(episodes[0].end_c,37)
    def test_replay_rejects_abrupt_refill(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),
                Change(0,"profile","closed"),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:1000 for k in ("water","ambient","heating","profile")}),[])
    def test_unknown_breaks_episode(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),Change(0,"profile","closed"),Change(450,"profile",None),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:1000 for k in ("water","ambient","heating","profile")}),[])
    def test_expired_source(self):
        events=[Change(0,"water",38),Change(0,"ambient",10),Change(0,"heating",False),Change(0,"profile","closed"),Change(900,"water",37)]
        self.assertEqual(replay(events,0,900,{k:60 for k in ("water","ambient","heating","profile")}),[])

    def test_stable_closed_cover_history(self):
        events=[Change(0,"profile","closed")]
        for t in range(0,14401,300):
            events.extend([Change(t,"water",38-t/14400),Change(t,"ambient",10),Change(t,"heating",False)])
        ttl={"water":900,"ambient":1800,"heating":900,"profile":86400}
        episodes=replay(events,0,14400,ttl)
        self.assertEqual(len(episodes),1)
        self.assertEqual(episodes[0].profile,"closed")
        self.assertAlmostEqual(episodes[0].end_c,37)
        self.assertEqual(replay(events,0,14400,{**ttl,"profile":1800}),[])
    def test_explicit_unknown_cover_still_breaks_long_replay(self):
        events=[Change(0,"profile","closed"),Change(7200,"profile",None)]
        for t in range(0,14401,300):
            events.extend([Change(t,"water",38-t/14400),Change(t,"ambient",10),Change(t,"heating",False)])
        self.assertEqual(replay(events,0,14400,{"water":900,"ambient":1800,"heating":900,"profile":86400}),[])
    def test_long_profile_does_not_extend_water_freshness(self):
        events=[Change(0,"profile","closed"),Change(0,"water",38)]
        for t in range(0,14401,300):
            events.extend([Change(t,"ambient",10),Change(t,"heating",False)])
        self.assertEqual(replay(events,0,14400,{"water":900,"ambient":1800,"heating":900,"profile":86400}),[])

class TariffTests(unittest.TestCase):
    def setUp(self): self.m=ThermalModel(.01,2.5,3)
    def test_cheap_preheat(self):
        p=optimize(self.m,36,[Interval(1,10,.05),Interval(1,10,.4,required_end=37)])
        self.assertIsNotNone(p)
        self.assertGreater(p.heating_hours[0],0)
        self.assertEqual(p.heating_hours[1],0)
    def test_power_down(self):
        p=optimize(self.m,36,[Interval(1,10,.05,False),Interval(1,10,.4,required_end=37)])
        self.assertIsNotNone(p)
        self.assertEqual(p.heating_hours[0],0)
    def test_impossible(self):
        self.assertIsNone(optimize(self.m,36,[Interval(1,10,.05,False,39)]))
    def test_two_sessions(self):
        p=optimize(self.m,37,[Interval(1,10,.05,required_end=38),Interval(1,10,.4,loss=.04),Interval(1,10,.05,required_end=38)])
        self.assertIsNotNone(p)
        self.assertGreaterEqual(p.temperatures[0],38)
        self.assertGreaterEqual(p.temperatures[2],38)
    def test_invalid_price(self):
        with self.assertRaises(ValueError): optimize(self.m,37,[Interval(1,10,-1)])

    def test_short_first_interval_can_be_essential_to_deadline(self):
        model=ThermalModel(.01,3,3)
        intervals=[Interval(1/120,8,.1),
                   Interval(11/60,8,.4,True,38.5,None,39)]
        # Off and on initially share a 0.1-degree bucket. Discarding the
        # slightly dearer warm path makes an achievable arrival look impossible.
        p=optimize(model,38,intervals)
        self.assertIsNotNone(p)
        self.assertGreater(p.heating_hours[0],0)
        self.assertGreaterEqual(p.temperatures[-1],38.5)
        self.assertLessEqual(p.temperatures[-1],39)
        # The refined final interval may stop precisely at the checkpoint.
        # Independently establish that the first interval really is necessary.
        cold=model.temperature(38,8,intervals[0].hours)
        self.assertLess(model.temperature(cold,8,intervals[1].hours,1),38.5)
        self.assertAlmostEqual(p.temperatures[-1],38.5,places=6)
        self.assertLess(p.cost,sum(i.hours*i.price*model.power for i in intervals))
        temp=38
        for interval,duration,end in zip(intervals,p.heating_hours,p.temperatures):
            self.assertGreaterEqual(duration,0)
            self.assertLessEqual(duration,interval.hours)
            coast=model.temperature(temp,interval.ambient,interval.hours-duration)
            temp=model.temperature(coast,interval.ambient,duration,1)
            self.assertAlmostEqual(temp,end,places=9)

    def test_free_heat_must_preserve_cool_path_for_upper_limit(self):
        model=ThermalModel(.01,3,3)
        intervals=[Interval(1/120,8,0),
                   Interval(1/120,8,.4,False,38,None,38.5)]
        # With free heat, preferring the warmest equal-cost path erases
        # the coast-only trajectory that respects the next comfort ceiling.
        p=optimize(model,38.505,intervals)
        self.assertIsNotNone(p)
        self.assertEqual(p.heating_hours,(0,0))
        self.assertLessEqual(p.temperatures[-1],38.5)
        self.assertGreaterEqual(p.temperatures[-1],38)

    def test_refinement_cannot_heat_during_block_to_make_arrival_feasible(self):
        model=ThermalModel(.01,3,3)
        intervals=[Interval(1/120,8,.1),
                   Interval(11/60,8,.4,False,38.5,None,39)]
        self.assertIsNone(optimize(model,38,intervals))

    def test_active_comfort_cannot_dip_before_late_heat(self):
        model=ThermalModel(.01,3,3)
        interval=Interval(.25,8,.4,True,38,None,39,
                          minimum_during=38,maximum_during=39)
        p=optimize(model,38.01,[interval])
        self.assertIsNotNone(p)
        coast=model.temperature(38.01,8,interval.hours-p.heating_hours[0])
        self.assertGreaterEqual(min(38.01,coast,p.temperatures[0]),38)
        self.assertLessEqual(max(38.01,coast,p.temperatures[0]),39)

    def test_no_accumulated_rounding_loss(self):
        model=ThermalModel(.008,2.4,3)
        p=optimize(model,38.03,[Interval(.25,10,.3,False)]*48)
        self.assertIsNotNone(p)
        self.assertAlmostEqual(p.temperatures[-1],model.temperature(38.03,10,12),places=9)
        self.assertEqual(p.cost,0)
    def test_trajectory_matches_exact_thermal_model(self):
        intervals=[Interval(.25,10,.05)]*24+[Interval(.25,10,.4)]*15+[Interval(.25,10,.4,required_end=38)]
        p=optimize(self.m,35.53,intervals)
        self.assertIsNotNone(p)
        temp=35.53
        for interval,h,end in zip(intervals,p.heating_hours,p.temperatures):
            coast=self.m.temperature(temp,interval.ambient,interval.hours-h)
            temp=self.m.temperature(coast,interval.ambient,h,1)
            self.assertAlmostEqual(end,temp,places=9)
            self.assertGreaterEqual(min(coast,temp),28-1e-8)
            self.assertLessEqual(max(coast,temp),40+1e-8)
        self.assertGreaterEqual(temp,38-1e-8)

    def test_flat_rate_analytical_latest_start(self):
        model=ThermalModel(.0105,2.944,3)
        intervals=[Interval(.12,11.21,.358828)]+[Interval(.25,11.21,.358828)]*9
        intervals[-1]=Interval(.25,11.21,.358828,required_end=38.5)
        plan=optimize(model,36,intervals)
        duration,_=model.late_heat(36,11.21,sum(i.hours for i in intervals),38.5)
        self.assertIsNotNone(plan)
        self.assertAlmostEqual(sum(plan.heating_hours),duration,places=8)
        self.assertEqual(plan.heating_hours[0],0)
        first=next(i for i,h in enumerate(plan.heating_hours) if h>1e-8)
        self.assertTrue(all(abs(h-i.hours)<1e-8 for h,i in
                            zip(plan.heating_hours[first+1:],intervals[first+1:])))
        self.assertAlmostEqual(plan.temperatures[-1],38.5,places=8)

    def test_analytical_candidate_rejects_heterogeneous_or_blocked_phases(self):
        from custom_components.hottub_manager.tariff_plan import flat_rate_candidate
        for second in (Interval(.25,10,.4,required_end=38),
                       Interval(.25,10,.1,False,38),
                       Interval(.25,9,.1,required_end=38),
                       Interval(.25,10,.1,required_end=38,loss=.02)):
            self.assertIsNone(flat_rate_candidate(self.m,38,
                (Interval(.25,10,.1),second)))

    def test_analytical_candidate_rejects_comfort_violation(self):
        from custom_components.hottub_manager.tariff_plan import flat_rate_candidate
        self.assertIsNone(flat_rate_candidate(self.m,38.01,
            (Interval(.25,10,.1,required_end=38,minimum_during=38),)))
