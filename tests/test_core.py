import unittest
from dataclasses import replace
from datetime import date, time, timedelta
from custom_components.hottub_manager.schedule import default_week, validate_week, materialize
from custom_components.hottub_manager.thermal import ThermalModel, evening_candidates

class ScheduleTests(unittest.TestCase):
    def test_defaults(self):
        week = default_week(38)
        validate_week(week,35,40)
        self.assertEqual(len(week),14)
        self.assertEqual(sum(s.enabled for s in week),9)
        self.assertEqual(week[10].start,time(10))
        self.assertEqual(len(materialize(week,date(2026,12,7),7,"Europe/London")),9)

    def test_cancel_only_one(self):
        week=default_week(38)
        occurrences=materialize(week,date(2026,12,7),7,"Europe/London",{"2026-12-07:0:0"})
        self.assertEqual(len(occurrences),8)
        self.assertEqual(occurrences[0].id,"2026-12-07:0:1")

    def test_independent_target(self):
        week=list(default_week(38))
        week[0]=replace(week[0],target=37)
        self.assertEqual(week[1].target,38)

    def test_overlap(self):
        week=list(default_week(38))
        week[1]=replace(week[1],start=time(6,15),end=time(6,45))
        with self.assertRaises(ValueError):
            validate_week(week,35,40)

    def test_dst_elapsed_duration(self):
        week=list(default_week(38))
        week[12]=replace(week[12],enabled=True,start=time(1,30),end=time(2))
        occurrence=materialize(week,date(2026,3,29),1,"Europe/London")[0]
        self.assertEqual(occurrence.end-occurrence.start,timedelta(minutes=30))
        self.assertEqual(occurrence.start.hour,1)

class ThermalTests(unittest.TestCase):
    def test_cooling(self):
        m=ThermalModel(.01,2.5,3)
        self.assertLess(m.temperature(40,10,1)-m.temperature(38,10,1),2)
        self.assertLess(m.temperature(38,0,1),m.temperature(38,10,1))

    def test_late_heat(self):
        m=ThermalModel(.01,2.5,3)
        hours,target=m.late_heat(35,10,6,39)
        cooled=m.temperature(35,10,6-hours)
        self.assertAlmostEqual(m.temperature(cooled,10,hours,1),target)

    def test_discount(self):
        m=ThermalModel(.01,2.5,3)
        plans=evening_candidates(m,37,10,38.5,.07,.35)
        self.assertEqual(plans[0].cutoff,40)

    def test_equal_prices(self):
        m=ThermalModel(.01,2.5,3)
        plans=evening_candidates(m,37,10,38.5,.35,.35)
        self.assertLess(plans[0].cutoff,40)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            ThermalModel(float("nan"),2,3)

if __name__ == "__main__":
    unittest.main()
