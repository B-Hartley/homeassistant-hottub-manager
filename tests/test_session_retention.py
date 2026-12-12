import unittest
from datetime import date,datetime,timedelta,timezone
from custom_components.hottub_manager.session_state import State,Booking,apply,decode,encode,retained,dated_occurrence_retired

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

    @staticmethod
    def key(day,index=0):
        return f"{day.isoformat()}:{day.weekday()}:{index}"

    def test_years_of_dated_extensions_cancellations_and_pulses(self):
        state=State()
        first=date(2026,1,1)
        for offset in range(800):
            day=first+timedelta(days=offset)
            start=datetime(day.year,day.month,day.day,6,tzinfo=timezone.utc).timestamp()
            booking=Booking(self.key(day),start,start+1800,38.5)
            state=apply(state,"scheduled_pulse",start-60,(booking,),expected_revision=state.revision,
                        id=booking.id,commissioned=True,blocked=False,occupied=False)
            state=apply(state,"extend",start+60,(booking,),expected_revision=state.revision)
            state=apply(state,"end",start+120,(booking,),expected_revision=state.revision,id=booking.id)
            state=decode(encode(state))
        self.assertLessEqual(len(state.bookings),34)
        self.assertLessEqual(len(state.cancelled),34)
        self.assertLessEqual(len(state.scheduled_pulse_consumed),34)

    def test_retention_keeps_ambiguous_live_and_recent_markers(self):
        now=datetime(2026,12,12,12,tzinfo=timezone.utc).timestamp()
        old=self.key(date(2026,9,1))
        recent=self.key(date(2026,12,11))
        future=self.key(date(2026,12,13))
        wrong_weekday="2026-09-01:0:0"
        invalid="2026-02-30:0:0"
        keys=(old,recent,future,wrong_weekday,invalid,"unknown","once:orphan")
        state=State(cancelled=keys,scheduled_pulse_consumed=keys)
        result=retained(state,now)
        self.assertEqual(result.cancelled,keys[1:])
        self.assertEqual(result.scheduled_pulse_consumed,keys[1:])
        self.assertEqual(state.cancelled,keys)
        # A still-live booking or owned request wins over a dated ID.
        live=Booking(old,now+3600,now+5400,38)
        self.assertIn(old,retained(state,now,(live,)).cancelled)
        self.assertIn(old,retained(State(cancelled=(old,),pulse_id=old,pulse_until=now+30),now).cancelled)

    def test_retire_consumed_oneoff_only_with_completed_booking(self):
        now=200000
        old=Booking("once:old",1000,2800,38)
        recent=Booking("once:recent",now-3600,now-1800,38)
        state=State(bookings=(old,recent),scheduled_pulse_consumed=(old.id,recent.id,"once:unknown"))
        updated=retained(state,now)
        self.assertEqual(updated.bookings,(recent,))
        self.assertEqual(updated.scheduled_pulse_consumed,(recent.id,"once:unknown"))

    def test_clock_margin_for_dated_records(self):
        day=date(2026,10,1)
        key=self.key(day)
        boundary=datetime(2026,11,3,tzinfo=timezone.utc).timestamp()
        self.assertFalse(dated_occurrence_retired(key,boundary-1))
        self.assertTrue(dated_occurrence_retired(key,boundary))
