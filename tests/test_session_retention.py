import unittest
from custom_components.hottub_manager.session_state import State,Booking,apply,decode,encode

class RetentionTests(unittest.TestCase):
    def test_repeated_daily_use(self):
        state=State()
        for day in range(150):
            now=100000+86400*day
            state=apply(state,"use_now",now,expected_revision=state.revision,id=f"once:{day}",target=38.5)
            state=decode(encode(state))
        self.assertLessEqual(len(state.bookings),2)
    def test_future_and_recent_preserved(self):
        now=200000
        state=State(bookings=(Booking("once:old",1000,2800,38),Booking("once:recent",now-3600,now-1800,38),
                              Booking("once:future",now+3600,now+5400,38)),
                    cancelled=("once:old","once:future","2026-12-07:0:0"))
        result=apply(state,"pause",now,expected_revision=0)
        self.assertEqual({b.id for b in result.bookings},{"once:recent","once:future"})
        self.assertEqual(result.cancelled,("once:future","2026-12-07:0:0"))
