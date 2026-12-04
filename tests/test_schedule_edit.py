import unittest
from datetime import datetime,timezone
from custom_components.hottub_manager.schedule_settings import default_settings
from custom_components.hottub_manager.schedule_edit import edit,validate_live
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
