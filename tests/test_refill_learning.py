"""Regression coverage for the 12 C refill and maintenance boundaries."""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from custom_components.hottub_manager.actuator import packet_thermal_ready
from custom_components.hottub_manager.activity import Signals
from custom_components.hottub_manager.episode_collection import Collector, Sample
from custom_components.hottub_manager.history_import import Change, exclude_water_changes
from custom_components.hottub_manager.learning import Episode, estimate, recovery_summary, planning_gain, planning_net_rate
from custom_components.hottub_manager.native_schedule import heat_due, timing_water
from custom_components.hottub_manager.observation_inputs import LearningInputs
from custom_components.hottub_manager.physical_observation import observe
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.source_config import measured_power
from custom_components.hottub_manager.spa_frames import decode_frame
from custom_components.hottub_manager.spa_transport import reading
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.water_sampling import WaterSampling

def frame(t=100, water=12.0, **kwargs):
    return decode_frame(dict(sequence=int(t)+1,received=t,target=28,minimum=26.5,
        maximum=40,connected=True,scale="Celsius",range_name="High",water=water,
        heating=True,native_mode="ready",pump1="Off",pump2="Off",circulation=True)|kwargs)

class RefillTests(unittest.TestCase):
    def test_cold_packet_visible_not_new_write_authority(self):
        f=frame()
        self.assertEqual(observe(f,100,28)["spa_physical_water"],12)
        self.assertFalse(packet_thermal_ready(reading(f,100)))
        for value in (0,4.9,43,float("nan"),"12",None):
            self.assertIsNone(frame(water=value).water)

    def test_cold_sampling_waits_five_minutes_and_resets_on_gap(self):
        sampling=WaterSampling()
        for t in range(100,400,30):
            f=frame(t)
            self.assertEqual(sampling.update(f,observe(f,t,28),t)["spa_water_sampling"],"flow_settling")
        f=frame(400)
        self.assertEqual(sampling.update(f,observe(f,400,28),400)["spa_water_sampling"],"flow_sample")
        f=frame(500)
        self.assertEqual(sampling.update(f,observe(f,500,28),500)["spa_water_sampling"],"flow_settling")

    def test_cold_cohort_needs_actual_quiet_heating_and_circulation(self):
        f=frame()
        physical=observe(f,100,28)|{"spa_water_sampling":"flow_sample"}
        for refill,cohort in ((False,"cold_recovery"),(True,"refill")):
            data=LearningInputs(100,f,physical,Signals(lid="closed",people=False,jets=False),
                               12,8,True,True,refill,3.35)
            self.assertEqual(data.sample().cohort,cohort)
            self.assertEqual(data.sample().power_kw,3.35)
            self.assertEqual(data.validation(data.sample()),(None,False))
            self.assertIsNone(data.switching(True))
            for changed in ({"enabled":False},{"heating":False},{"frame":frame(circulation=False)},
                            {"frame":frame(pump1="High")},{"signals":Signals(lid="open",people=False,jets=False)},
                            {"physical":physical|{"spa_water_sampling":"flow_settling"}}):
                from dataclasses import replace
                self.assertIsNone(replace(data,**changed).sample())

    def test_cold_episode_uses_long_windows_and_keeps_meter_evidence(self):
        c=Collector()
        episode=None
        # Quantised 2.24 C/h curve, sampled every 30 s.
        for t in range(0,3601,30):
            e=c.push(Sample(t,12.5+round(2.24*t/3600*2)/2,8.5,True,"closed","refill",3.35))
            if e:
                self.assertIsNone(episode)
                episode=e
        self.assertIsNotNone(episode)
        self.assertGreaterEqual(episode.hours,.75)
        self.assertEqual(episode.cohort,"refill")
        self.assertAlmostEqual(episode.power_kw,3.35)

    def test_refill_is_separate_from_ordinary_model(self):
        normal=ThermalModel(.0105,2.86,3.35)
        refill=ThermalModel(.0105,2.36,3.35)
        ordinary=[Episode(38,normal.temperature(38,a,4),a,4,False,"closed") for a in (5,7,10)]
        ordinary += [Episode(34,normal.temperature(34,a,1,1),a,1,True,"closed") for a in (5,7,10)]
        recovery=[Episode(t,refill.temperature(t,8.5,1,1),8.5,1,True,"closed","refill",3.35)
                  for t in (12.5,17,24)]
        self.assertEqual(estimate(ordinary+recovery),estimate(ordinary))
        summary=recovery_summary(ordinary+recovery,.0105)
        self.assertAlmostEqual(summary["recovery_gain"],2.36)
        self.assertEqual(summary["recovery_heating_count"],3)
        self.assertEqual(summary["recovery_power_kw"],3.35)
        model=estimate(ordinary)|summary
        self.assertAlmostEqual(planning_gain(model),2.36)
        self.assertLessEqual(planning_net_rate(3,model,8.5,38.5),2.05)
        self.assertEqual(planning_net_rate(1.8,model,8.5,38.5),1.8)

    def test_qualified_cold_reading_does_not_use_standby_assumption(self):
        physical=observe(frame(),100,28)|{"spa_water_sampling":"flow_sample","spa_water_report_may_be_held":False}
        self.assertEqual(timing_water(physical,{}),(11.5,"qualified_water_with_allowance"))
        start=datetime(2026,12,19,10,tzinfo=timezone.utc)
        booking=Occurrence("test",start,start+timedelta(minutes=30),38.5)
        self.assertEqual(heat_due(booking,1.8,11.5),start-timedelta(hours=12))
        self.assertIsNone(heat_due(booking,1.8,0))

    def test_history_drain_intervals_remove_carry_forward(self):
        changes=[Change(t,"water",w) for t,w in ((0,38),(59,37.5),(75,22),(100,12),(101,12.5))]
        result=exclude_water_changes(changes,[(60,100)],0,120)
        self.assertEqual([x.value for x in result if x.field=="water"],[38,37.5,None,12.5])
        self.assertEqual({x.field for x in result if x.timestamp==60},{"water","heating","ambient","profile"})

    def test_power_mapping_units_and_freshness(self):
        now=datetime(2026,12,19,tzinfo=timezone.utc)
        def value(v,u,at=now):
            return measured_power({"sensor.power":SimpleNamespace(state=v,attributes={"unit_of_measurement":u},
                last_reported=at)},"sensor.power",now)
        self.assertAlmostEqual(value("3350","W"),3.35)
        self.assertAlmostEqual(value("3.35","kW"),3.35)
        for x in (value("3350","kWh"),value("unknown","W"),value("3350","W",now-timedelta(minutes=3))):
            self.assertIsNone(x)

    def test_recovery_invalid_gain_and_diagnostics_explain_exclusions(self):
        from custom_components.hottub_manager.learning import diagnostics
        invalid = [
            Episode(12, 40, 8, .25, True, "closed", "refill"),
            Episode(20, 20, 8, 1, False, "closed", "cold_recovery"),
        ]
        self.assertEqual(recovery_summary(invalid, .01)["recovery_heating_count"], 0)
        evidence = [
            *invalid,
            Episode(30, 31, 8, 2, None, "closed"),
            Episode(30, 31, 8, .1, True, "closed"),
            Episode(30, 31, 28, 1, True, "closed"),
        ]
        classes=diagnostics(evidence)["episode_classification"]
        self.assertEqual(classes, {"separate_recovery_cohort":2,"invalid_sample":1,
                                   "duration":1,"ambient_gap":1})
        self.assertEqual(recovery_summary([Episode(32,34,8,1,True,"closed",power_kw=3.3)],
                                         None)["heating_power_kw"],3.3)

    def test_history_excludes_open_interval_and_ignores_unrelated_maintenance(self):
        from custom_components.hottub_manager.history_import import replay
        vals={"water":12,"ambient":8,"heating":True,"profile":"closed"}
        changes=[Change(0,k,v) for k,v in vals.items()]
        self.assertEqual(exclude_water_changes(changes,[(-20,-1),(100,200)],0,90),changes)
        self.assertEqual({x.value for x in exclude_water_changes(changes,[(-10,None)],0,90)},{None})
        self.assertEqual(replay(changes,0,3600,{k:3600 for k in vals}),[])

    def test_power_without_clock_and_invalid_preferences(self):
        from custom_components.hottub_manager.source_config import preferences
        self.assertEqual(measured_power({"sensor.power":SimpleNamespace(state="3400",
            attributes={"unit_of_measurement":"W"})},"sensor.power"),3.4)
        for bad in (None,float("nan"),"38.5"):
            with self.assertRaises(ValueError):
                preferences({"normal_target":bad,"finish_threshold":28,"net_rate":2})
