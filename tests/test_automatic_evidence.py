import unittest
from dataclasses import replace
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from custom_components.hottub_manager.automatic_evidence import AutomaticEvidence,Evidence,fresh_value,source_evidence
from custom_components.hottub_manager.session_state import Booking

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.t=AutomaticEvidence()
        self.b=Booking("a",0,300,38)
    def step(self,n,e,blocked=False):
        return self.t.update(datetime.fromtimestamp(n,timezone.utc),self.b,
                             replace(e,people_at=n,lid_at=n),blocked)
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

    def sample(self,n,people=True,lid="open",people_at=None,lid_at=None):
        return self.t.update(datetime.fromtimestamp(n,timezone.utc),self.b,
            Evidence(people,lid,False,n if people_at is None else people_at,
                     n if lid_at is None else lid_at))

    def test_retained_source_cannot_extend(self):
        for n in (150,180,210,240):
            self.assertIsNone(self.sample(n,people_at=n,lid_at=150))
        self.assertFalse(self.t.used)

    def test_both_source_spans_required_even_when_each_sample_fresh(self):
        self.sample(150)
        self.sample(180,lid_at=170)
        self.assertIsNone(self.sample(210,lid_at=190))
        self.assertEqual(self.sample(240,lid_at=220),"auto_extend")

    def test_out_of_order_source_discards_use_and_keeps_high_water(self):
        for n in (0,30,60):
            self.sample(n)
        self.assertTrue(self.t.used)
        self.assertIsNone(self.sample(90,people_at=45))
        self.assertFalse(self.t.used)
        self.assertIsNone(self.sample(120,people_at=59))
        self.assertEqual(self.t.samples[0],(60,True))
        self.assertIsNone(self.sample(150))
        self.assertFalse(self.t.used)

    def test_same_timestamp_changed_classification_rejected(self):
        self.sample(100)
        self.assertIsNone(self.sample(130,lid="closed",lid_at=100))
        self.assertEqual(self.t.samples[1],(100,"open"))
        self.assertFalse(self.t.used)

    def test_missing_provenance_cannot_start_streak(self):
        for n in (150,180,210,240):
            r=self.t.update(datetime.fromtimestamp(n,timezone.utc),self.b,
                            Evidence(True,"open",False))
            self.assertIsNone(r)
        self.assertFalse(self.t.used)

    def test_source_gap_resets_confirmed_use_even_with_regular_polls(self):
        for n in (0,30,60):
            self.sample(n)
        self.assertTrue(self.t.used)
        for n in (90,120,150):
            self.sample(n,False,"closed",people_at=60,lid_at=60)
        self.assertIsNone(self.sample(180,False,"closed"))
        self.assertFalse(self.t.used)

    def test_prebooking_sample_does_not_count(self):
        self.b=Booking("b",100,300,38)
        self.sample(100,people_at=50,lid_at=50)
        self.sample(130)
        self.assertIsNone(self.sample(150))
        self.sample(160)
        self.assertTrue(self.t.used)

    def test_unknown_transition_can_restart_finish_after_verified_use(self):
        for n in (0,30,60):
            self.sample(n)
        self.t.update(datetime.fromtimestamp(90,timezone.utc),self.b,Evidence(False,None,False,90,None))
        for n in range(120,300,30):
            self.assertIsNone(self.sample(n,False,"closed"))
        self.assertTrue(self.t.used)
        self.assertIsNone(self.sample(299,False,"closed"))
