import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.activity import (
    Activity,Profile,Signals,classify,observed_profile,extension_end)

class ActivityTests(unittest.TestCase):
    def test_quick_soak(self):
        s=Signals(lid="half_open",people=True,jets=False)
        self.assertEqual(classify(s),Activity.OCCUPIED)
        self.assertEqual(observed_profile(s),Profile.QUICK)

    def test_full_soak(self):
        s=Signals(lid="open",people=True,jets=True)
        self.assertEqual(classify(s),Activity.OCCUPIED)
        self.assertEqual(observed_profile(s),Profile.JETS)

    def test_filtration_not_use(self):
        self.assertEqual(classify(Signals(lid="closed",people=False,circulation=True)),Activity.IDLE)

    def test_indirect_signals_not_occupancy(self):
        self.assertEqual(classify(Signals(lid="open",garage_door=True,jets=True)),Activity.PREPARING)

    def test_unknown(self):
        self.assertEqual(classify(Signals()),Activity.UNKNOWN)
        self.assertEqual(observed_profile(Signals(lid="open")),Profile.AUTO)

    def test_possible_finish(self):
        self.assertEqual(classify(Signals(lid="closed",people=False,jets=False),True),Activity.POSSIBLY_FINISHED)

    def test_extension(self):
        end=datetime(2026,1,1,19,30,tzinfo=timezone.utc)
        args=dict(now=end+timedelta(minutes=28),scheduled_end=end,
                  activity=Activity.OCCUPIED,manual_finished=False,blocked=False,enabled=True)
        self.assertEqual(extension_end(**args),end+timedelta(minutes=30))
        self.assertEqual(extension_end(**(args|{"manual_finished":True})),end)
        self.assertEqual(extension_end(**(args|{"blocked":True})),end)
        self.assertEqual(extension_end(**(args|{"now":end+timedelta(minutes=30)})),end)
        self.assertEqual(extension_end(**(args|{"next_session_start":end+timedelta(minutes=29)})),end+timedelta(minutes=29))
