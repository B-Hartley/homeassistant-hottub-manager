import unittest
from custom_components.hottub_manager.model_validation import Validator,Reading
from custom_components.hottub_manager.thermal import ThermalModel

class ValidationTests(unittest.TestCase):
    def test_frozen_model(self):
        v=Validator()
        m=ThermalModel(.01,2.5,1)
        for t in range(0,1801,30):
            v.observe(Reading(t,m.temperature(35,10,t/3600,1),10,True),.01 if t==0 else .02,2.5 if t==0 else 4)
        s=v.summary()
        self.assertEqual(s["validation_heating_count"],1)
        self.assertAlmostEqual(s["validation_heating_mae"],0)
    def test_gap(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(Reading(1800,34,10,False),.01,2.5)
        self.assertEqual(v.summary()["validation_cooling_count"],0)
    def test_unknown(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(None)
        self.assertIsNone(v.start)
    def test_abrupt(self):
        v=Validator()
        v.observe(Reading(0,35,10,False),.01,2.5)
        v.observe(Reading(30,33,10,False),.01,2.5)
        self.assertEqual(v.summary()["validation_cooling_count"],0)
    def test_bias(self):
        v=Validator()
        for t in range(0,1801,30):
            v.observe(Reading(t,35,10,False),.01,2.5)
        self.assertGreater(v.summary()["validation_cooling_bias"],0)

    def endpoint(self,v,t,water=None,*,target=35,ambient=10,heating=False,sequence=None,enabled=True,loss=.01,gain=2.5):
        return v.observe(Reading(t,water,ambient,heating,target,t+1 if sequence is None else sequence),
                         loss,gain,allow_unmeasured_cooling=enabled)

    def test_endpoint_cooling_freezes_model_and_requires_real_end(self):
        v=Validator()
        m=ThermalModel(.01,2.5,1)
        self.endpoint(v,0,35)
        for t in range(30,1801,30):
            self.endpoint(v,t,loss=.02,gain=4)
        self.assertEqual(v.summary()["validation_cooling_count"],0)
        self.assertTrue(self.endpoint(v,1830,m.temperature(35,10,1830/3600),loss=.02,gain=4))
        self.assertEqual(v.summary()["validation_cooling_count"],1)
        self.assertEqual(v.summary()["validation_cooling_endpoint_count"],1)
        self.assertAlmostEqual(v.summary()["validation_cooling_mae"],0)
        restored=Validator()
        restored.restore(v.export())
        self.assertEqual(restored.summary(),v.summary())

    def test_unmeasured_water_cannot_start_or_bridge_heating_or_legacy(self):
        v=Validator()
        self.endpoint(v,0)
        self.assertIsNone(v.start)
        self.endpoint(v,30,35,heating=True)
        self.endpoint(v,60,heating=True)
        self.assertIsNone(v.start)
        v.observe(Reading(90,35,10,False),.01,2.5)
        v.observe(Reading(120,None,10,False),.01,2.5)
        self.assertIsNone(v.start)

    def test_endpoint_cooling_rejects_broken_conditions(self):
        for kwargs in ({"target":35.5},{"ambient":12},{"heating":True},
                       {"sequence":1},{"enabled":False}):
            with self.subTest(kwargs=kwargs):
                v=Validator()
                self.endpoint(v,0,35)
                self.endpoint(v,30,**kwargs)
                self.assertIsNone(v.start)
        v=Validator()
        self.endpoint(v,0,35)
        self.endpoint(v,91)
        self.assertIsNone(v.start)

    def test_duplicate_does_not_advance_window_or_count_twice(self):
        v=Validator()
        self.endpoint(v,0,35)
        for t in range(30,1801,30):
            self.endpoint(v,t)
            self.endpoint(v,t)
        self.assertEqual(v.last.timestamp,1800)
        self.endpoint(v,1830,34.8)
        self.endpoint(v,1830,34.8)
        self.assertEqual(v.summary()["validation_cooling_count"],1)

    def test_endpoint_expiry_and_abrupt_change(self):
        v=Validator()
        self.endpoint(v,0,35)
        for t in range(30,9031,30):
            self.endpoint(v,t)
        self.assertIsNone(v.start)
        self.endpoint(v,9060,34)
        self.endpoint(v,9090)
        self.endpoint(v,9120,32)
        self.assertEqual(v.start.timestamp,9120)
        self.assertEqual(v.summary()["validation_cooling_count"],0)

    def test_endpoint_flags_preserve_old_history_and_filter_invalid_rows(self):
        v=Validator()
        v.restore({"cooling":[.1,.2],"heating":[.3]})
        self.assertEqual(v.summary()["validation_cooling_count"],2)
        self.assertEqual(v.summary()["validation_cooling_endpoint_count"],0)
        v.restore({"cooling":[.1,"bad",.3],"heating":[],"cooling_endpoint_flags":[True,True,False]})
        self.assertEqual(v.summary()["validation_cooling_count"],2)
        self.assertEqual(v.summary()["validation_cooling_endpoint_count"],1)
