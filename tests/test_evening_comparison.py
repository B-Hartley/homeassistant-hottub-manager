import unittest
from datetime import datetime,timedelta,timezone
from dataclasses import replace
from custom_components.hottub_manager.evening_comparison import compare_evening
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.octopus_rates import Rate
from custom_components.hottub_manager.tariff_windows import Event


class EveningComparisonTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,17,23,30,tzinfo=timezone.utc)
        start=self.now+timedelta(hours=19,minutes=30)
        self.booking=Occurrence("evening",start,start+timedelta(minutes=30),38.5)
        self.cutoff=self.now+timedelta(hours=6)
        self.rates=tuple(Rate(self.now+timedelta(minutes=30*i),
            self.now+timedelta(minutes=30*(i+1)),.066 if i<12 else .358828,True)
            for i in range(39))
        self.args=dict(zone="Europe/London",water=37.5,water_basis="qualified_water_with_allowance",
            ambient=9,model={"loss":.0105,"gain":2.86,"cooling_count":11,"heating_count":57},
            power=3.35,cheap=.066,standard=.358828,rates=self.rates,events=(),eligible=True)

    def compare(self,now=None,booking=None,**kwargs):
        return compare_evening(now or self.now,booking or self.booking,**(self.args|kwargs))

    def test_overnight_savings_are_advisory_and_bounded(self):
        r=self.compare()
        self.assertEqual(r["evening_comparison_status"],"advisory")
        self.assertTrue(r["evening_tariff_projected"])
        self.assertEqual(r["evening_night_end"],self.cutoff)
        self.assertEqual(r["evening_cutoff"],40)
        self.assertLess(r["evening_best_cost"],r["evening_no_overnight_cost"])
        self.assertGreater(r["evening_best_kwh"],r["evening_no_overnight_kwh"])
        self.assertAlmostEqual(r["evening_saving"],r["evening_no_overnight_cost"]-r["evening_best_cost"])
        self.assertLess(r["evening_max_cost"],r["evening_booked_cost"])
        self.assertNotIn("target",r)

    def test_low_price_advantage_does_not_always_justify_earlier_heat(self):
        rates=tuple(replace(r,price=.35 if r.start<self.cutoff else .351) for r in self.rates)
        r=self.compare(cheap=.35,standard=.351,rates=rates)
        self.assertEqual(r["evening_comparison_status"],"advisory")
        self.assertIsNone(r["evening_cutoff"])
        self.assertEqual(r["evening_saving"],0)

    def test_requires_complete_nonconflicting_rates(self):
        for rates in ((),self.rates[:5]+self.rates[6:],self.rates[:-1],
                      self.rates[:12]+(replace(self.rates[12],price=.1),)+self.rates[13:],
                      self.rates[:5]+(self.rates[4],)+self.rates[5:]):
            self.assertEqual(self.compare(rates=rates)["evening_comparison_status"],"tariff_coverage_incomplete")

    def test_special_events_and_conditions_withhold_comparison(self):
        for event in (Event(self.now,self.now+timedelta(hours=1),"down",True),
                      Event(self.cutoff,self.cutoff+timedelta(hours=1),"discount",True,.01)):
            self.assertEqual(self.compare(events=(event,))["evening_comparison_status"],"special_event_excluded")
        self.assertEqual(self.compare(eligible=False)["evening_comparison_status"],"conditions_unverified")
        self.assertEqual(self.compare(water_basis="standby_assumption")["evening_comparison_status"],"water_or_ambient_unverified")
        self.assertEqual(self.compare(model={"loss":None})["evening_comparison_status"],"model_unavailable")
        self.assertEqual(self.compare(water=28)["evening_comparison_status"],"standby_heat_not_modelled")

    def test_no_morning_booking_or_after_cutoff_comparison(self):
        morning=Occurrence("morning",self.cutoff+timedelta(minutes=30),self.cutoff+timedelta(hours=1),38.5)
        self.assertEqual(self.compare(booking=morning)["evening_comparison_status"],"outside_evening_comparison_window")
        self.assertEqual(self.compare(now=self.cutoff)["evening_comparison_status"],"outside_evening_comparison_window")

    def test_partial_night_uses_only_remaining_rate_intervals(self):
        r=self.compare(now=self.now+timedelta(hours=2),rates=self.rates[4:])
        self.assertEqual(r["evening_comparison_status"],"advisory")
        self.assertLessEqual(r["evening_overnight_hours"],4)
