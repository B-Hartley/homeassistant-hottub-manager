import unittest
import json
from dataclasses import replace
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from custom_components.hottub_manager.automatic_evidence import AutomaticEvidence,Evidence,SourceSample,fresh_value,source_evidence,read_evidence
from custom_components.hottub_manager.session_state import Booking

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.t=AutomaticEvidence()
        self.b=Booking("a",0,300,38)
    def step(self,n,e,blocked=False):
        e=replace(e,people_sample=SourceSample(("people",),n,e.people),
                  lid_sample=SourceSample(("lid",),n,e.lid))
        return self.t.update(datetime.fromtimestamp(n,timezone.utc),self.b,e,blocked)
    def test_extension(self):
        for n in range(0,211,30): r=self.step(n,Evidence(True,"open",False))
        self.assertEqual(r,"auto_extend")
    def test_finish(self):
        for n in range(0,61,30): self.step(n,Evidence(True,"half_open",False))
        for n in range(90,271,30): r=self.step(n,Evidence(False,"closed",False))
        self.assertEqual(r,"auto_finish")
    def test_no_prior_use(self):
        for n in range(0,271,30): r=self.step(n,Evidence(False,"closed",False))
        self.assertIsNone(r)
    def test_block_resets(self):
        for n in range(0,211,30): self.step(n,Evidence(True,"open",False))
        self.assertIsNone(self.step(240,Evidence(True,"open",False),True))
        self.assertIsNone(self.step(270,Evidence(True,"open",False)))
    def test_unknown_lid(self):
        for n in range(0,271,30): r=self.step(n,Evidence(True,None,False))
        self.assertIsNone(r)
    def test_timestamp(self):
        now=datetime.now(timezone.utc)
        s=SimpleNamespace(state="on",attributes={"source_updated_at":now.isoformat()})
        self.assertEqual(fresh_value({"x":s},"x",now),"on")
        self.assertIsNone(fresh_value({"x":s},"x",now+timedelta(seconds=91)))
        s.attributes={}
        self.assertIsNone(fresh_value({"x":s},"x",now))

    def test_source_evidence_reasons(self):
        now=datetime.now(timezone.utc)
        state=SimpleNamespace(state="off",attributes={},last_reported=now)
        states={"x":state}
        self.assertEqual(source_evidence(states,None,now)[1],"not_configured")
        self.assertEqual(source_evidence(states,"missing",now)[1],"unavailable")
        self.assertEqual(source_evidence(states,"x",now)[1],"missing_source_timestamp")
        for stamp,reason in (("bad","invalid_source_timestamp"),
                             (now.replace(tzinfo=None),"invalid_source_timestamp"),
                             (now+timedelta(seconds=1),"future_source_timestamp"),
                             (now-timedelta(seconds=91),"stale_source_timestamp")):
            state.attributes["source_updated_at"]=stamp
            self.assertEqual(source_evidence(states,"x",now)[1],reason)
            self.assertIsNone(fresh_value(states,"x",now))
        state.attributes["source_updated_at"]=now-timedelta(seconds=90)
        self.assertEqual(source_evidence(states,"x",now),("off","fresh",90))
        state.state="unavailable"
        self.assertEqual(source_evidence(states,"x",now)[1],"unavailable")

    def test_packet_pumps_override_cached_switches_and_preserve_unknown(self):
        from custom_components.hottub_manager.automatic_evidence import read_evidence
        now=datetime.now(timezone.utc)
        states={"person":SimpleNamespace(state="off",attributes={"source_updated_at":now}),
                "lid":SimpleNamespace(state="Closed",attributes={"source_updated_at":now}),
                "pump1":SimpleNamespace(state="off",attributes={}),
                "pump2":SimpleNamespace(state="off",attributes={})}
        bindings={"people":"person","lid":"lid","jets":"pump1","jets_second":"pump2"}
        self.assertTrue(read_evidence(states,bindings,now,physical_pumps=("Off","Off")).finished)
        for pumps in (("Off",None),("High","Off"),(None,None)):
            self.assertFalse(read_evidence(states,bindings,now,physical_pumps=pumps).finished)
        states["lid"].attributes={}
        self.assertFalse(read_evidence(states,bindings,now,physical_pumps=("Off","Off")).finished)

    def test_source_age_uses_actual_elapsed_time_across_a_clock_fold(self):
        zone=ZoneInfo("Europe/London")
        stamp=datetime(2026,10,25,1,59,45,tzinfo=zone,fold=0)
        now=datetime(2026,10,25,1,0,15,tzinfo=zone,fold=1)
        states={"lid":SimpleNamespace(state="Closed",attributes={"source_updated_at":stamp})}
        self.assertEqual(source_evidence(states,"lid",now),("Closed","fresh",30))
        self.assertEqual(source_evidence(states,"lid",now.replace(tzinfo=None))[1],"invalid_source_timestamp")

class SourceDwellTests(unittest.TestCase):
    """Exercise the real source readers through automatic session decisions."""

    def setUp(self):
        self.tracker=AutomaticEvidence()
        self.booking=Booking("session",1000,1400,38)
        self.states={}
        self.bindings={"people":"binary_sensor.people","lid":"sensor.lid"}
        self.atomic={}

    def observe(self,at,*,people=True,lid="open",people_at=None,lid_at=None):
        stamps={"people":at if people_at is None else people_at,
                "lid":at if lid_at is None else lid_at}
        values={"people":"on" if people else "off","lid":lid}
        for role,value in values.items():
            stamp=stamps[role]
            self.states[self.bindings[role]]=SimpleNamespace(state=value,attributes={
                "source_updated_at":datetime.fromtimestamp(stamp,timezone.utc).isoformat()})
            if role in self.atomic:
                self.states[self.atomic[role]]=SimpleNamespace(state=json.dumps({
                    "v":1,"kind":"occupancy" if role=="people" else "classification",
                    "at":stamp,"value":value}),attributes={})
        now=datetime.fromtimestamp(at,timezone.utc)
        evidence=read_evidence(self.states,self.bindings,now,physical_pumps=("Off","Off"),
                               atomic_bindings=self.atomic)
        return self.tracker.update(now,self.booking,evidence)

    def each_source_mode(self):
        for atomic in ({},{"people":"sensor.people_frame","lid":"sensor.lid_frame"}):
            self.setUp()
            self.atomic=atomic
            yield bool(atomic)

    def test_one_fresh_frame_cannot_establish_use_or_extend_a_session(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                self.booking=replace(self.booking,start=800,end=1100)
                for at in (1000,1030,1060,1090):
                    self.assertIsNone(self.observe(at,people_at=1000,lid_at=1000))
                self.assertFalse(self.tracker.used)

    def test_both_independent_sources_must_advance(self):
        for atomic in self.each_source_mode():
            for stalled in ("people","lid"):
                with self.subTest(atomic=atomic,stalled=stalled):
                    self.tracker=AutomaticEvidence()
                    self.booking=replace(self.booking,start=800,end=1100)
                    for at in (1000,1030,1060,1090):
                        self.assertIsNone(self.observe(at,**{stalled+"_at":1000}))
                    self.assertFalse(self.tracker.used)

    def test_duplicate_polls_preserve_but_do_not_advance_a_valid_dwell(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                self.booking=replace(self.booking,start=800,end=1100)
                for at,stamp in ((1000,1000),(1015,1000),(1030,1030),(1045,1030)):
                    self.assertIsNone(self.observe(at,people_at=stamp,lid_at=stamp))
                    self.assertFalse(self.tracker.used)
                self.assertEqual(self.observe(1060),"auto_extend")

    def test_finish_duration_requires_progress_from_both_sources(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                for at in (1000,1030,1060): self.observe(at)
                self.assertTrue(self.tracker.used)
                for at in (1090,1120,1150,1180,1210,1240):
                    self.assertIsNone(self.observe(at,people=False,lid="closed"))
                # Local time reached three minutes, but the lid source has
                # only proved 150 seconds of closed-cover evidence.
                self.assertIsNone(self.observe(1270,people=False,lid="closed",lid_at=1240))
                self.assertEqual(self.observe(1280,people=False,lid="closed",lid_at=1270),"auto_finish")

    def test_regressed_sample_is_not_a_new_baseline_on_repeated_polls(self):
        for atomic in self.each_source_mode():
            for role in ("people","lid"):
                with self.subTest(atomic=atomic,role=role):
                    self.tracker=AutomaticEvidence()
                    self.booking=replace(self.booking,start=900,end=1200)
                    for at in (1000,1030,1060): self.observe(at)
                    self.assertTrue(self.tracker.used)
                    for at in (1090,1120):
                        self.assertIsNone(self.observe(at,**{role+"_at":1040}))
                        self.assertFalse(self.tracker.used)
                    self.assertIsNone(self.observe(1150))
                    self.assertFalse(self.tracker.used)

    def test_changed_value_with_same_sample_time_revokes_prior_use(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                for at in (1000,1030,1060): self.observe(at)
                self.assertTrue(self.tracker.used)
                self.assertIsNone(self.observe(1090,people=False,lid="closed",people_at=1060,lid_at=1060))
                self.assertFalse(self.tracker.used)
                for at in range(1120,1361,30):
                    self.assertIsNone(self.observe(at,people=False,lid="closed"))

    def test_source_rebinding_does_not_carry_usage_into_the_new_source(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                for at in (1000,1030,1060): self.observe(at)
                self.assertTrue(self.tracker.used)
                if atomic:
                    self.atomic["people"]="sensor.replacement_frame"
                else:
                    self.bindings["people"]="binary_sensor.replacement_people"
                for at in range(1090,1361,30):
                    self.assertIsNone(self.observe(at,people=False,lid="closed"))
                self.assertFalse(self.tracker.used)

    def test_rebinding_one_source_cannot_rewind_the_other_sources_watermark(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                self.booking=replace(self.booking,start=900,end=1200)
                for at in (1000,1030,1060): self.observe(at)
                self.assertTrue(self.tracker.used)
                if atomic:
                    self.atomic["people"]="sensor.replacement_frame"
                else:
                    self.bindings["people"]="binary_sensor.replacement_people"
                for at,lid_stamp in ((1090,1000),(1120,1030),(1150,1060)):
                    self.assertIsNone(self.observe(at,lid_at=lid_stamp))
                    self.assertFalse(self.tracker.used)

    def test_source_gap_resets_even_when_polling_never_stopped(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                for at in (1000,1030,1060): self.observe(at)
                for at in (1090,1120,1150): self.observe(at,people_at=1060,lid_at=1060)
                self.assertTrue(self.tracker.used)
                self.assertIsNone(self.observe(1160))
                self.assertFalse(self.tracker.used)

    def test_missing_provenance_cannot_establish_automatic_use(self):
        self.booking=replace(self.booking,start=800,end=1100)
        for at in (1000,1030,1060,1090):
            self.assertIsNone(self.tracker.update(datetime.fromtimestamp(at,timezone.utc),
                self.booking,Evidence(True,"open",False)))
        self.assertFalse(self.tracker.used)
        self.tracker=AutomaticEvidence()
        for at in (1000,1030,1060): self.observe(at)
        self.assertTrue(self.tracker.used)
        people,lid=self.tracker.samples
        evidence=Evidence(None,"closed",False,
            replace(people,timestamp=1090,value=None),replace(lid,timestamp=1090,value="closed"))
        self.assertIsNone(self.tracker.update(datetime.fromtimestamp(1090,timezone.utc),self.booking,evidence))
        self.assertTrue(self.tracker.used)
        self.assertIsNone(self.tracker.occupied_since)
        self.assertIsNone(self.tracker.finished_since)

    def test_each_reader_keeps_exact_independent_timestamps_and_identity(self):
        for atomic in self.each_source_mode():
            with self.subTest(atomic=atomic):
                self.observe(1000,people_at=995,lid_at=990)
                samples=self.tracker.samples
                self.assertEqual(tuple(s.timestamp for s in samples),(995,990))
                self.assertEqual(tuple(s.identity[0] for s in samples),("people","lid"))
                expected=self.atomic if atomic else self.bindings
                self.assertEqual(tuple(s.identity[2] for s in samples),
                                 (expected["people"],expected["lid"]))

    def test_unusable_or_wrong_clock_source_resets_dwell_without_erasing_prior_use(self):
        for atomic in self.each_source_mode():
            for stamp in (900,1091,1090000):
                with self.subTest(atomic=atomic,stamp=stamp):
                    self.tracker=AutomaticEvidence()
                    for at in (1000,1030,1060): self.observe(at)
                    self.assertTrue(self.tracker.used)
                    self.assertIsNone(self.observe(1090,people_at=stamp))
                    self.assertTrue(self.tracker.used)
                    self.assertIsNone(self.tracker.occupied_since)
                    self.assertIsNone(self.tracker.finished_since)
            for at in (1100,1130,1160): self.observe(at)
            self.assertTrue(self.tracker.used)
            source=self.atomic["people"] if atomic else self.bindings["people"]
            self.states[source].state="invalid json" if atomic else "on"
            self.states[source].attributes={"source_updated_at":"not a timestamp"}
            now=datetime.fromtimestamp(1190,timezone.utc)
            evidence=read_evidence(self.states,self.bindings,now,physical_pumps=("Off","Off"),
                                   atomic_bindings=self.atomic)
            self.assertIsNone(self.tracker.update(now,self.booking,evidence))
            self.assertTrue(self.tracker.used)
            self.assertIsNone(self.tracker.occupied_since)
            self.assertIsNone(self.tracker.finished_since)
            # A later valid sample cannot hide a source outage longer than
            # the permitted gap, even though observer polling continued.
            self.tracker.update(datetime.fromtimestamp(1220,timezone.utc),self.booking,evidence)
            self.assertIsNone(self.observe(1260))
            self.assertFalse(self.tracker.used)
