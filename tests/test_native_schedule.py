import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.native_schedule import native_proposal,legacy_target,compare_legacy
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.grid_inputs import GridInputs
from custom_components.hottub_manager.event_inputs import Feed
from custom_components.hottub_manager.tariff_windows import Event

class NativeScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,13,16,10,tzinfo=timezone.utc)
        start=self.now.replace(hour=19,minute=0)
        self.session=Occurrence("booking",start,start+timedelta(minutes=30),38.5)
        self.physical={"spa_status":"fresh_high_range","spa_target_agreement":"match",
            "spa_native_mode":"ready","spa_thermal_source":"packet","spa_physical_target":34,
            "spa_physical_water":None,"spa_water_report_may_be_held":True,"spa_physical_heating":False}
        self.args=dict(session=self.session,physical=self.physical,grid=GridInputs(.075,.35,"clear","clear"),
            feed=Feed(),event_down=False,paused=False,net_rate=1.8,zone="Europe/London")

    def proposal(self,now=None,**kw):
        return native_proposal(now or self.now,**(self.args|kw))

    def test_legacy_like_ramp_independent_of_held_or_absent_water(self):
        p=self.proposal()
        self.assertEqual((p.target,p.reason),(34,"planned_preheat"))
        for water in (None,28,40):
            self.assertEqual(self.proposal(physical=self.physical|{"spa_physical_water":water}),p)

    def test_monotonic_bounded_ramp_then_standby(self):
        values=[self.proposal(self.session.start-timedelta(minutes=m)).target for m in range(600,-1,-5)]
        self.assertEqual(values,sorted(values))
        self.assertEqual(values[0],28)
        self.assertEqual(values[-1],38.5)
        self.assertTrue(all(28<=v<=38.5 and v*2==round(v*2) for v in values))
        self.assertEqual(self.proposal(self.session.end).target,28)

    def test_no_booking_pause_and_power_down(self):
        self.assertEqual(self.proposal(session=None).target,28)
        self.assertEqual(self.proposal(paused=True).target,28)
        self.assertEqual(self.proposal(event_down=True).target,28)
        self.assertEqual(self.proposal(grid=GridInputs(None,None,"clear","active")).target,28)
        self.assertIsNone(self.proposal(grid=GridInputs(None,None,"unknown","clear")).target)
        self.assertIsNone(self.proposal(feed=Feed(status="stale")).target)

    def test_unverified_native_thermostat_cannot_raise_target(self):
        for key,value in (("spa_status","stale_packet"),("spa_native_mode","rest"),
            ("spa_target_agreement","mismatch"),("spa_thermal_source","legacy_entity"),
            ("spa_physical_heating",None),("spa_physical_target",True)):
            with self.subTest(key=key):
                self.assertIsNone(self.proposal(physical=self.physical|{key:value}).target)

    def test_active_target_and_power_down_event(self):
        self.assertEqual(self.proposal(self.session.start).target,38.5)
        down=Event(self.now-timedelta(minutes=1),self.now+timedelta(minutes=10),"down",True)
        self.assertEqual(self.proposal(events=(down,),event_down=True).target,28)

    def test_overnight_preheat_only_for_matching_booking_date(self):
        now=self.now.replace(hour=23,minute=45)
        start=now+timedelta(hours=5)
        morning=Occurrence("morning",start,start+timedelta(minutes=30),38.5)
        self.assertGreater(self.proposal(now,session=morning).target,28)
        evening=Occurrence("evening",start+timedelta(hours=14),start+timedelta(hours=14,minutes=30),38.5)
        self.assertEqual(self.proposal(now,session=evening).target,28)

    def test_invalid_rate_or_booking_is_not_a_heating_plan(self):
        for rate in (True,.1,0,float("nan")):
            self.assertIsNone(self.proposal(net_rate=rate).target)
        self.assertIsNone(self.proposal(session=Occurrence("x",self.session.start,self.session.end,40.5)).target)

    def test_legacy_is_a_read_only_rounded_comparison(self):
        states={"sensor.old":SimpleNamespace(state="33.9",attributes={"unit_of_measurement":"°C"})}
        raw,status=legacy_target(states,"sensor.old")
        self.assertEqual((raw,status),(33.9,"reported"))
        compared,data=compare_legacy(self.proposal(),raw,status)
        self.assertEqual((compared.comparison,data["native_legacy_difference"]),("match",0))
        states["sensor.old"].state="36.0"
        raw,status=legacy_target(states,"sensor.old")
        compared,data=compare_legacy(self.proposal(),raw,status)
        self.assertEqual(data["native_legacy_difference"],-2)
        self.assertEqual(self.proposal().target,34)

    def test_missing_wrong_unit_or_invalid_benchmark_never_changes_proposal(self):
        for value,unit in (("unknown","°C"),("nan","°C"),("41","°C"),("95","°F")):
            raw,status=legacy_target({"sensor.old":SimpleNamespace(state=value,attributes={"unit_of_measurement":unit})},"sensor.old")
            self.assertIsNone(raw)
            compared,data=compare_legacy(self.proposal(),raw,status)
            self.assertEqual(compared.comparison,"withheld")
            self.assertIsNone(data["native_legacy_difference"])
            self.assertEqual(self.proposal().target,34)
