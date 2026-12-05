import unittest
from custom_components.hottub_manager.gesture_observation import GestureObservation
from custom_components.hottub_manager.gesture_planning import manual_command
from custom_components.hottub_manager.session_state import State,Booking

class GestureObservationTests(unittest.TestCase):
    def setUp(self): self.g=GestureObservation()
    def tick(self,t,target,agreement="match"):
        return self.g.update(t,{"spa_status":"fresh_high_range","spa_target_agreement":agreement,"spa_physical_target":target})
    def test_unattributed(self):
        self.assertEqual(self.tick(0,38.5),"baseline")
        self.assertEqual(self.tick(30,34),"unattributed_finish")
        self.assertEqual(self.tick(60,40),"unattributed_use_now")
    def test_gap(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(100,34),"baseline")
    def test_mismatch(self):
        self.tick(0,38.5)
        self.assertEqual(self.tick(30,34,"mismatch"),"unverified_readback")
        self.assertEqual(self.tick(60,34),"baseline")
    def test_custom_threshold(self):
        b=Booking("x",0,1800,38.5)
        self.assertIsNone(manual_command(State(),(b,),100,38.5,35,origin="verified_external",finish_threshold=34))
        self.assertEqual(manual_command(State(),(b,),100,38.5,33.5,origin="verified_external",finish_threshold=34)[0],"gesture_finish")
    def test_unknown_grid(self):
        self.assertIsNone(manual_command(State(),(),100,38.5,40,origin="verified_external",new_id="x",blocked=None))
