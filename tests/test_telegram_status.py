import unittest
from datetime import datetime,timezone,timedelta
from custom_components.hottub_manager.telegram_status import status
from custom_components.hottub_manager.session_state import State,Booking
from custom_components.hottub_manager.maintenance import chlorine_status

class StatusTests(unittest.TestCase):
    def test_fresh(self):
        now=datetime(2026,12,5,10,tzinfo=timezone.utc)
        start=now+timedelta(hours=1)
        b=Booking("x",start.timestamp(),start.timestamp()+1800,38.5)
        data=dict(water=37.2,observed_at=now,session_revision=0,next_session=start,next_target=38.5,estimated_ready=start)
        self.assertIn("Estimated ready:",status(State(),(b,),now,"Europe/London",data,available=True))
        self.assertIn("unavailable",status(State(),(b,),now+timedelta(seconds=91),"Europe/London",data,available=True))
        self.assertIn("Schedule paused",status(State(paused=True),(b,),now,"Europe/London",data,available=True))
    def test_maintenance(self):
        self.assertEqual(chlorine_status(None,100)["status"],"unknown")
        self.assertEqual(chlorine_status(0,259200)["status"],"due")
        self.assertEqual(chlorine_status(0,100)["status"],"recorded")
        self.assertEqual(chlorine_status(200,100)["status"],"unknown")

    def test_status_does_not_assume_legacy_ownership_or_fresh_water(self):
        now=datetime(2026,12,14,9,tzinfo=timezone.utc)
        data=dict(water=38,observed_at=now,spa_water_report_may_be_held=True)
        message=status(State(),(),now,"Europe/London",data,available=True)
        self.assertIn("planner status (not proof of physical control)",message)
        self.assertIn("Reported water: 38.0°C",message)
        self.assertIn("current temperature unverified",message)
        self.assertNotIn("observation only",message)
        stale=status(State(),(),now+timedelta(seconds=91),"Europe/London",data,available=True)
        self.assertIn("Reported water: unavailable",stale)
        self.assertNotIn("Water report may be retained",stale)
