import unittest
from custom_components.hottub_manager.model_validation import Validator,Reading

class PersistenceTests(unittest.TestCase):
    def test_roundtrip(self):
        a=Validator()
        a.restore({"cooling":[.2,-.1],"heating":[.3]})
        b=Validator()
        b.restore(a.export())
        self.assertEqual(a.summary(),b.summary())
        self.assertIsNone(b.start)
    def test_bounds(self):
        a=Validator()
        a.restore({"cooling":[.1]*200,"heating":[float("nan"),True,100,.2]})
        self.assertEqual(a.summary()["validation_cooling_count"],100)
        self.assertEqual(a.summary()["validation_heating_count"],1)
    def test_provisional_status(self):
        a=Validator()
        a.restore({"cooling":[.1]*20,"heating":[.1]*10})
        self.assertEqual(a.summary()["validation_status"],"within_provisional_limits")
        a.restore({"cooling":[.1]*20,"heating":[.6]*10})
        self.assertEqual(a.summary()["validation_status"],"review_model_error")
    def test_completed_flag(self):
        a=Validator()
        for t in range(0,1800,30):
            self.assertFalse(a.observe(Reading(t,35,10,False),.01,2.5))
        self.assertTrue(a.observe(Reading(1800,35,10,False),.01,2.5))
