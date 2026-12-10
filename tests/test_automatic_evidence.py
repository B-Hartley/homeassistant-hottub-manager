import unittest
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from custom_components.hottub_manager.automatic_evidence import AutomaticEvidence,Evidence,fresh_value,source_evidence
from custom_components.hottub_manager.session_state import Booking

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.t=AutomaticEvidence()
        self.b=Booking("a",0,300,38)
    def step(self,n,e,blocked=False):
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
