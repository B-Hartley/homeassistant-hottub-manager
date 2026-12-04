import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from custom_components.hottub_manager.event_inputs import read_events,active_down

class NativeOctoplusTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,1,1,12,tzinfo=timezone.utc)
        self.row={"start":(self.now-timedelta(minutes=10)).isoformat(),"end":(self.now+timedelta(minutes=10)).isoformat()}
        self.options={"octopus_power_down_events":"down","octopus_power_up_events":"up"}
        self.states={k:SimpleNamespace(state=self.now.isoformat(),attributes={"account_id":"example","event_type":"octopus_energy_all_octoplus_power_"+k+"_sessions", "available_events":[self.row], "joined_events":[],"events":[]}) for k in ("down","up")}
    def test_available_ignored(self):
        f=read_events(self.states,self.options,self.now)
        self.assertEqual(f.status,"fresh")
        self.assertEqual(f.events,())
    def test_joined_down(self):
        self.states["down"].attributes["joined_events"]=[self.row]
        self.assertTrue(active_down(read_events(self.states,self.options,self.now),self.now))
    def test_joined_up_not_free(self):
        self.states["up"].attributes["events"]=[self.row]
        f=read_events(self.states,self.options,self.now)
        self.assertEqual(len(f.events),1)
        self.assertIsNone(f.events[0].price)
    def test_stale(self):
        self.states["down"].state=(self.now-timedelta(hours=2)).isoformat()
        self.assertEqual(read_events(self.states,self.options,self.now).status,"stale")
    def test_account_mismatch(self):
        self.states["up"].attributes["account_id"]="other"
        self.assertEqual(read_events(self.states,self.options,self.now).status,"invalid")
