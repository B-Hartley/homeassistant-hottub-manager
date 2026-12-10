"""Source and consumer contract tests; no HA or Frigate runtime required."""
import json
import unittest
from datetime import datetime,timezone
from types import SimpleNamespace
from scripts.frigate_evidence_producer import ClassificationEvidence,OccupancyEvidence,occupancy_value
from custom_components.hottub_manager.frame_evidence import read_packet
from custom_components.hottub_manager.automatic_evidence import read_evidence

class ProducerTests(unittest.TestCase):
    def test_classification_requires_three_distinct_confident_frames_and_republishes(self):
        c=ClassificationEvidence()
        for at in (100,120):
            self.assertEqual(c.observe("cam",at,"Closed",.95,.8,at+1)["value"],"unknown")
        self.assertEqual(c.observe("cam",140,"Closed",.95,.8,141)["value"],"Closed")
        p=c.observe("cam",160,"Closed",.95,.8,161)
        self.assertEqual(p,{"v":1,"kind":"classification","at":160,"value":"Closed"})
        self.assertEqual(c.observe("cam",180,"Open",.99,.8,181)["value"],"unknown")
        self.assertEqual(c.observe("cam",200,"Open",.5,.8,201)["value"],"unknown")
        for at in (220,240):
            self.assertEqual(c.observe("cam",at,"Closed",.95,.8,at+1)["value"],"unknown")
        self.assertEqual(c.observe("cam",260,"Closed",.95,.8,261)["value"],"Closed")
        c.reset()
        self.assertEqual(c.observe("cam",280,"Closed",.95,.8,281)["value"],"unknown")

    def test_classification_invalid_delay_and_repeat_never_build_a_streak(self):
        c=ClassificationEvidence()
        self.assertIsNone(c.observe("cam",100,"Closed",.95,.8,116))
        for at in (100,100,90,90):
            p=c.observe("cam",at,"Closed",.95,.8,at+1)
            self.assertTrue(p is None or p["value"]=="unknown")
        for at in (200,250,300):
            self.assertEqual(c.observe("cam",at,"Closed",.95,.8,at+1)["value"],"unknown")
        self.assertEqual(c.observe("cam",310,"Closed",float("nan"),.8,311)["value"],"unknown")
        self.assertIsNone(c.observe("cam",330,"Closed",.95,.8,329))

    def test_stationary_people_and_ambiguous_candidates(self):
        person={"label":"person","current_zones":["spa"],"false_positive":False,"end_time":None,
                "stationary":True}
        self.assertEqual(occupancy_value([person],"spa",True),"on")
        self.assertEqual(occupancy_value([person|{"current_zones":["garden"]}],"spa",True),"unknown")
        self.assertEqual(occupancy_value([person|{"false_positive":True}],"spa",True),"unknown")
        self.assertEqual(occupancy_value([person|{"end_time":100}],"spa",True),"unknown")
        self.assertEqual(occupancy_value([],"spa",True),"off")
        self.assertEqual(occupancy_value([],"spa",False),"unknown")
        self.assertEqual(occupancy_value([{}],"spa",True),"unknown")

    def test_occupancy_heartbeat_changes_immediate_and_stamp_source(self):
        o=OccupancyEvidence()
        self.assertEqual(o.observe(100,[],"spa",True,101)["value"],"off")
        self.assertIsNone(o.observe(105,[],"spa",True,106))
        p=o.observe(110,[],"spa",True,111)
        self.assertEqual((p["at"],p["value"]),(110,"off"))
        person={"label":"person","current_zones":["spa"],"false_positive":False}
        self.assertEqual(o.observe(111,[person],"spa",True,112)["value"],"on")
        self.assertEqual(o.observe(112,[],"spa",False,113)["value"],"unknown")
        self.assertIsNone(o.observe(112,[],"spa",True,113))
        self.assertIsNone(o.observe(113,[],"spa",True,140))

class ConsumerTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.fromtimestamp(1000,timezone.utc)
        self.states={"sensor.frame":SimpleNamespace(state="",attributes={}),
                     "sensor.lid":SimpleNamespace(state="Closed",attributes={"source_updated_at":self.now})}
    def run_packet(self,**changes):
        self.states["sensor.frame"].state=json.dumps({"v":1,"kind":"classification","at":999,"value":"closed",**changes})
        return read_packet(self.states,"sensor.frame","lid","sensor.lid",self.now)
    def test_atomic_packet_and_reference(self):
        self.assertEqual(self.run_packet(),("closed","fresh",1))
        self.assertEqual(self.run_packet(value="open")[1],"source_disagrees")
        self.states["sensor.lid"].state="unavailable"
        self.assertEqual(self.run_packet()[1],"reference_unavailable")
    def test_stale_unknown_wrong_kind_and_invalid_packet(self):
        for changes,status in (({"at":909},"stale_source_timestamp"),
            ({"at":1001},"future_source_timestamp"),({"value":"unknown"},"source_unverified"),
            ({"kind":"occupancy"},"invalid_frame_evidence"),({"v":True},"invalid_frame_evidence"),
            ({"at":True},"invalid_frame_evidence"),({"at":float("nan")},"invalid_frame_evidence"),
            ({"extra":1},"invalid_frame_evidence")):
            self.assertEqual(self.run_packet(**changes)[1],status)
    def test_bad_configured_frame_never_uses_fresh_legacy_timestamp(self):
        self.states["sensor.frame"].state="bad json"
        self.states["binary_sensor.people"]=SimpleNamespace(state="off",attributes={"source_updated_at":self.now})
        bindings={"lid":"sensor.lid","people":"binary_sensor.people"}
        self.assertTrue(read_evidence(self.states,bindings,self.now,physical_pumps=("Off","Off")).finished)
        self.assertFalse(read_evidence(self.states,bindings,self.now,physical_pumps=("Off","Off"),
            atomic_bindings={"lid":"sensor.frame"}).finished)
