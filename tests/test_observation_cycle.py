import unittest
from dataclasses import replace
from custom_components.hottub_manager.observation_cycle import ObservationCycle,ProgramSnapshot


class ObservationCycleTests(unittest.TestCase):
    def test_defer_is_source_bound_time_bound_and_never_carries_a_program(self):
        pending=ProgramSnapshot("refreshing","climate.spa",1,started=100,deadline=115)
        self.assertTrue(pending.may_defer(100,"climate.spa"))
        self.assertTrue(pending.may_defer(114.99,"climate.spa"))
        for now in (99,115,116,float("nan"),True):
            self.assertFalse(pending.may_defer(now,"climate.spa"))
        self.assertFalse(pending.may_defer(101,"climate.other"))
        for changed in (replace(pending,program=object()),replace(pending,status="ready"),
                        replace(pending,deadline=116),replace(pending,generation=True),
                        replace(pending,started=None)):
            self.assertFalse(changed.may_defer(101,"climate.spa"))

    def test_expiry_latches_and_late_result_never_revives_the_cycle(self):
        cycle=ObservationCycle()
        generation=cycle.begin(100)
        self.assertEqual(cycle.snapshot("climate.spa",115).status,"refresh_timed_out")
        self.assertFalse(cycle.complete(generation,114,True))
        self.assertEqual(cycle.snapshot("climate.spa",114).status,"refresh_timed_out")
        later=cycle.begin(120)
        self.assertTrue(cycle.complete(later,121,True))
        self.assertEqual(cycle.snapshot("climate.spa",121).status,"ready")

    def test_completion_itself_enforces_deadline_without_an_intermediate_reader(self):
        cycle=ObservationCycle()
        token=cycle.begin(100)
        self.assertFalse(cycle.complete(token,115,True))
        self.assertEqual(cycle.status,"refresh_timed_out")

    def test_failed_or_retired_refresh_cannot_publish_a_late_result(self):
        for closed in (False,True):
            with self.subTest(closed=closed):
                cycle=ObservationCycle()
                token=cycle.begin(100)
                if closed:
                    cycle.close()
                else:
                    cycle.fail(token)
                self.assertFalse(cycle.complete(token,101,True))
                self.assertFalse(cycle.snapshot("climate.spa",101).may_defer(101,"climate.spa"))
                if closed:
                    with self.assertRaises(RuntimeError):
                        cycle.begin(102)

    def test_outdated_generation_cannot_publish_or_fail_the_new_refresh(self):
        cycle=ObservationCycle()
        old=cycle.begin(100)
        current=cycle.begin(101)
        self.assertFalse(cycle.complete(old,102,True))
        cycle.fail(old)
        self.assertTrue(cycle.snapshot("climate.spa",102).may_defer(102,"climate.spa"))
        self.assertFalse(cycle.complete(current,102,False))
        self.assertEqual(cycle.status,"unavailable")
