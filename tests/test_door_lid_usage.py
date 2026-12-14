"""Replay door and lid state transitions without camera or actuator access."""
import unittest
from custom_components.hottub_manager.activity import Signals
from custom_components.hottub_manager.door_lid_usage import DoorLidUsage
from custom_components.hottub_manager.usage_tracker import UsageTracker
from custom_components.hottub_manager.usage_history import summarize
from custom_components.hottub_manager.session_state import Booking

class DoorLidTests(unittest.TestCase):
    def setUp(self):
        self.t=DoorLidUsage()

    def sample(self,now,lid,**kw):
        return self.t.update(now,Signals(lid=lid,people=False,jets=False,**kw))

    def entered(self):
        self.sample(0,"closed")
        self.t.door_opened(5)
        self.t.lid_changed(10,"half_open")
        self.t.lid_changed(15,"open")
        self.assertEqual(self.sample(29,"open").activity,"preparing")
        self.assertEqual(self.sample(30,"open").activity,"probable_occupied")

    def test_entry_requires_real_door_first(self):
        for scenario in ("no_door","door_after_lid","old_door","startup_open"):
            with self.subTest(scenario=scenario):
                self.setUp()
                if scenario!="startup_open":
                    self.sample(0,"closed")
                if scenario=="old_door":
                    self.t.door_opened(1)
                    for n in range(30,331,30):
                        self.sample(n,"closed")
                    self.t.lid_changed(332,"open")
                    now=360
                else:
                    self.t.lid_changed(10,"open")
                    if scenario=="door_after_lid":
                        self.t.door_opened(11)
                    now=40
                result=self.sample(now,"open",lights=True)
                self.assertNotEqual(result.activity,"probable_occupied")
                self.assertFalse(self.t.latched)

    def test_entry_does_not_require_people_detection(self):
        self.entered()
        self.assertEqual(self.sample(60,"open",lights=True).confidence,"probable")
        self.assertEqual(self.t.update(90,Signals(lid="open",people=True,jets=False)).confidence,"confirmed")

    def test_open_glitch_between_polls_does_not_start(self):
        self.sample(0,"closed")
        self.t.door_opened(1)
        self.t.lid_changed(2,"open")
        self.t.lid_changed(8,"closed")
        self.assertEqual(self.sample(30,"closed").activity,"idle")
        self.assertFalse(self.t.latched)

    def test_short_unknown_and_half_open_changes_do_not_end_use(self):
        self.entered()
        self.assertEqual(self.sample(60,"open").lid,"open")
        self.t.lid_changed(61,None)
        self.assertEqual(self.sample(65,None).activity,"probable_occupied")
        self.assertEqual(self.sample(80,None).activity,"unknown")
        self.t.lid_changed(81,"half_open")
        self.assertEqual(self.sample(90,"half_open").activity,"probable_occupied")
        self.assertEqual(self.sample(110,"half_open").lid,"half_open")
        self.assertTrue(self.t.latched)

    def test_four_minute_false_close_without_exit_does_not_finish(self):
        self.entered()
        self.t.lid_changed(60,"closed")
        for n in range(60,301,30):
            r=self.sample(n,"closed")
            self.assertFalse(r.finished)
        self.assertEqual(r.activity,"finish_unconfirmed")
        self.t.lid_changed(302,"open")
        self.assertEqual(self.sample(330,"open").activity,"probable_occupied")
        self.assertTrue(self.t.latched)

    def test_exit_door_corroborates_three_minute_closure(self):
        self.entered()
        self.t.lid_changed(60,"closed")
        self.t.door_opened(75)
        for n in range(60,211,30):
            self.assertFalse(self.sample(n,"closed").finished)
        r=self.sample(240,"closed")
        self.assertTrue(r.finished)
        self.assertEqual(r.closed_seconds,180)
        self.assertFalse(self.t.latched)

    def test_no_exit_requires_longer_and_no_positive_light_evidence(self):
        self.entered()
        for n in range(60,361,30):
            self.assertFalse(self.sample(n,"closed",lights=True).finished)
        r=self.sample(390,"closed",lights=False)
        self.assertTrue(r.finished)
        self.assertEqual(r.closed_seconds,330)

    def test_jet_activity_interrupts_closure(self):
        self.entered()
        for n in range(60,211,30):
            self.sample(n,"closed")
        self.assertFalse(self.t.update(240,Signals(lid="closed",jets=True)).finished)
        self.t.door_opened(245)
        for n in range(270,421,30):
            self.assertFalse(self.sample(n,"closed").finished)
        self.assertTrue(self.sample(450,"closed").finished)

    def test_inferred_usage_history_is_explicit_and_advice_is_bounded(self):
        t=UsageTracker()
        b=Booking("a",0,300,38)
        def update(n,lid,**kw):
            s=Signals(lid=lid,people=False,jets=False)
            return t.update(n,s,b,inference=self.t.update(n,s),**kw)
        update(0,"closed")
        self.t.door_opened(5)
        self.t.lid_changed(10,"open")
        for n in range(30,301,30):
            r=update(n,"open")
        self.assertEqual(r.status,"suggest_extension")
        self.assertEqual(r.extension_until,600)
        self.assertIsNone(update(330,"open",blocked=True).extension_until)
        self.t.lid_changed(360,"closed")
        self.t.door_opened(375)
        for n in range(360,541,30):
            r=update(n,"closed")
        self.assertEqual(r.completed.confidence,"inferred")
        self.assertEqual(r.completed.end,360)
        self.assertEqual(summarize([r.completed],600,"UTC")["inferred_count"],1)

    def test_long_sample_gap_does_not_adopt_cached_open_lid(self):
        self.entered()
        self.assertNotEqual(self.sample(200,"open").activity,"probable_occupied")
        self.assertFalse(self.t.latched)
