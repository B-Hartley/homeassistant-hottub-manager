"""Mixed-tariff regressions and physical checks for late-heat refinement."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import unittest

from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.tariff_plan import (
    Interval,Plan,_refine_flat_periods,optimize,
)
from custom_components.hottub_manager.thermal import ThermalModel


class TariffPeriodRefinementTests(unittest.TestCase):
    def setUp(self):
        self.model=ThermalModel(.01,3,3)

    def replay(self,water,intervals,durations):
        temperatures=[]
        cost=0.
        for interval,duration in zip(intervals,durations):
            self.assertGreaterEqual(duration,0)
            self.assertLessEqual(duration,interval.hours)
            thermal=(self.model if interval.loss is None else
                     ThermalModel(interval.loss,self.model.gain,self.model.power))
            coast=thermal.temperature(water,interval.ambient,interval.hours-duration)
            end=thermal.temperature(coast,interval.ambient,duration,1)
            lower=28 if interval.minimum_during is None else interval.minimum_during
            upper=40 if interval.maximum_during is None else interval.maximum_during
            self.assertGreaterEqual(min(water,coast,end),lower-1e-8)
            self.assertLessEqual(max(water,coast,end),upper+1e-8)
            if not interval.allowed:
                self.assertEqual(duration,0)
            if interval.required_end is not None:
                self.assertGreaterEqual(end,interval.required_end-1e-8)
            if interval.maximum_end is not None:
                self.assertLessEqual(end,interval.maximum_end+1e-8)
            temperatures.append(end)
            cost+=duration*self.model.power*interval.price
            water=end
        return Plan(cost,tuple(durations),tuple(temperatures))

    def test_evening_and_morning_forecast_does_not_buy_morning_fragment(self):
        # The partial initial interval used to supply three minutes of heat
        # at 09:12 to avoid a later discrete duty step, despite a flat day rate.
        now=datetime(2026,1,12,9,11,tzinfo=timezone.utc)
        evening=Occurrence("evening",now.replace(hour=19,minute=0),
                           now.replace(hour=19,minute=30),38.5)
        tomorrow=now+timedelta(days=1)
        morning=Occurrence("morning",tomorrow.replace(hour=6,minute=0),
                           tomorrow.replace(hour=6,minute=30),38.5)
        result=forecast(self.model,37,10,now,[evening,morning],
                        "Europe/London",.08,.3)
        self.assertEqual(result["status"],"advisory")
        duration,_=self.model.late_heat(37,10,
            (evening.start-now).total_seconds()/3600,evening.target)
        latest=evening.start-timedelta(hours=duration)
        self.assertLess(abs((result["heat_start"]-latest).total_seconds()),.01)
        self.assertEqual(result["timeline"][0]["heating_minutes"],0)
        self.assertEqual(result["timeline"][-1]["end"],morning.end.isoformat())
        # Cheap-night storage remains useful for the following morning.
        self.assertTrue(any(row["price"]==.08 and row["heating_minutes"]>0
                            for row in result["timeline"]))
        for session in (evening,morning):
            arrival=next(row for row in result["timeline"]
                         if row["end"]==session.start.isoformat())
            self.assertGreaterEqual(arrival["temperature"],session.target)
            self.assertLessEqual(arrival["temperature"],session.target+.5)

    def test_refinement_saves_energy_and_preserves_price_boundary_storage(self):
        intervals=[Interval(1,10,.08),Interval(1,10,.08),
                   Interval(1,10,.4,False),Interval(1,10,.4,False)]
        original=self.replay(35,intervals,(1,0,0,0))
        intervals[-1]=replace(intervals[-1],required_end=original.temperatures[-1])
        result=_refine_flat_periods(self.model,35,intervals,original,28,40)
        self.assertEqual(result.heating_hours[0],0)
        self.assertLess(result.cost,original.cost)
        self.assertLess(sum(result.heating_hours),sum(original.heating_hours))
        self.assertAlmostEqual(result.temperatures[1],original.temperatures[1],places=9)
        self.assertEqual(result.heating_hours[2:],(0,0))
        replayed=self.replay(35,intervals,result.heating_hours)
        for actual,expected in zip(replayed.temperatures,result.temperatures):
            self.assertAlmostEqual(actual,expected,places=9)
        self.assertAlmostEqual(result.temperatures[-1],original.temperatures[-1],places=9)

    def test_intermediate_deadline_stops_heat_moving_to_later_checkpoint(self):
        intervals=[Interval(1,10,.3),Interval(1,10,.3),
                   Interval(1,10,.3),Interval(1,10,.3)]
        original=self.replay(35,intervals,(.5,0,.5,0))
        intervals[1]=replace(intervals[1],required_end=original.temperatures[1])
        intervals[3]=replace(intervals[3],required_end=original.temperatures[3])
        result=_refine_flat_periods(self.model,35,intervals,original,28,40)
        self.assertEqual(result.heating_hours[0],0)
        self.assertEqual(result.heating_hours[2],0)
        self.assertLess(result.cost,original.cost)
        replayed=self.replay(35,intervals,result.heating_hours)
        for index in (1,3):
            self.assertAlmostEqual(replayed.temperatures[index],
                                   original.temperatures[index],places=9)

    def test_continuous_comfort_can_require_early_heat(self):
        intervals=[Interval(1,10,.3,minimum_during=35)]*2
        original=self.replay(35,intervals,(1,0))
        # The endpoint can be reached later with less heat, but that would
        # first cool below the occupied session's lower comfort boundary.
        result=_refine_flat_periods(self.model,35,intervals,original,28,40)
        self.assertEqual(result,original)

    def test_ambient_and_loss_changes_keep_their_original_boundary(self):
        for last in (Interval(1,5,.3),Interval(1,10,.3,loss=.02)):
            with self.subTest(last=last):
                intervals=[Interval(1,10,.3),Interval(1,10,.3),last]
                original=self.replay(35,intervals,(1,0,0))
                result=_refine_flat_periods(self.model,35,intervals,original,28,40)
                self.assertEqual(result.heating_hours[0],0)
                self.assertAlmostEqual(result.temperatures[1],
                                       original.temperatures[1],places=9)
                replayed=self.replay(35,intervals,result.heating_hours)
                self.assertAlmostEqual(replayed.temperatures[-1],
                                       result.temperatures[-1],places=9)

    def test_invalid_tail_is_checked_after_an_infeasible_checkpoint(self):
        impossible=Interval(.01,10,.3,required_end=39)
        invalid=(Interval(.25,10,-.1),Interval(-.25,10,.3),
                 Interval(.25,float("nan"),.3),
                 Interval(.25,10,.3,required_end=38,maximum_end=37),
                 Interval(.25,10,.3,loss=-.01),
                 Interval(.25,10,.3,minimum_during=float("nan")),
                 Interval(.25,10,.3,fixed_target=38))
        for interval in invalid:
            with self.subTest(interval=interval):
                with self.assertRaises(ValueError):
                    optimize(self.model,28,[impossible,interval])

    def test_coast_only_period_does_not_gain_a_roundoff_heat_start(self):
        intervals=[Interval(.07,10,.3)]+[Interval(.25,10,.3)]*30
        intervals.append(Interval(.25,10,.08))
        result=optimize(self.model,38,intervals)
        self.assertTrue(all(hours==0 for hours in result.heating_hours))
        self.assertEqual(result.cost,0)
