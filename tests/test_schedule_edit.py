import unittest
from datetime import datetime,timezone,date,timedelta
from custom_components.hottub_manager.schedule_settings import default_settings
from custom_components.hottub_manager.schedule_edit import edit,validate_live,prune_overrides
from custom_components.hottub_manager.session_state import State,Booking

class EditTests(unittest.TestCase):
    def setUp(self):
        self.s=default_settings(38.5)
    def edit(self,scope,day,index,patch):
        return edit(self.s,scope,day,index,patch,35.5,40,"Europe/London")
    def test_week_copy(self):
        r=self.edit("week",0,0,{"target":37})
        self.assertEqual(r["week"][0]["target"],37)
        self.assertEqual(self.s["week"][0]["target"],38.5)
    def test_date_and_reset(self):
        self.s=self.edit("date","2026-12-07",0,{"enabled":False})
        self.assertTrue(self.s["week"][0]["enabled"])
        self.assertEqual(self.edit("date","2026-12-07",0,None)["overrides"],{})
    def test_overlap_rejected(self):
        with self.assertRaises(ValueError): self.edit("week",0,1,{"start":"06:15","end":"06:45"})
    def test_unknown_field(self):
        with self.assertRaises(ValueError): self.edit("week",0,0,{"day":2})
    def test_conflict_one_off(self):
        now=datetime(2026,12,7,5,tzinfo=timezone.utc)
        t=now.timestamp()+3600
        with self.assertRaises(ValueError):
            validate_live(self.s,State(bookings=(Booking("once:x",t,t+1800,38),)),now,"Europe/London",35.5,40)

    def test_old_overrides_retired_only_on_edit(self):
        first=date(2024,1,1)
        for i in range(366):
            self.s["overrides"][(first+timedelta(days=i)).isoformat()]={"0":{"enabled":False}}
        now=datetime(2026,12,12,12,tzinfo=timezone.utc)
        self.s["overrides"].pop(first.isoformat())
        self.s["overrides"]["2026-12-11"]={"0":{"enabled":False}}
        result=edit(self.s,"date","2026-12-13",0,{"target":39},35.5,40,"Europe/London",now=now)
        self.assertEqual(set(result["overrides"]),{"2026-12-11","2026-12-13"})
        self.assertEqual(len(self.s["overrides"]),366)
        with self.assertRaisesRegex(ValueError,"retained schedule history"):
            edit(self.s,"date","2024-01-02",0,{"target":39},35.5,40,"Europe/London",now=now)

    def test_home_timezone_cutoff(self):
        self.s["overrides"]={"2026-06-01":{"0":{"enabled":False}},"2026-06-02":{"0":{"enabled":False}}}
        now=datetime(2026,7,4,23,30,tzinfo=timezone.utc)
        self.assertEqual(set(prune_overrides(self.s,now,"Europe/London")["overrides"]),{"2026-06-02"})

    def test_new_targets_require_half_degree_step_without_invalidating_old_data(self):
        self.s["week"][0]["target"]=38.2
        result=self.edit("week",0,1,{"target":39})
        self.assertEqual(result["week"][0]["target"],38.2)
        for target in (38.2,True,float("nan"),"39"):
            with self.subTest(target=target),self.assertRaises(ValueError):
                self.edit("week",0,1,{"target":target})
