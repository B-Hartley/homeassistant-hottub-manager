import unittest
from types import SimpleNamespace as NS
from custom_components.hottub_manager.ha_light_evidence import report


class LightEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.climate=NS(platform="spaclient",config_entry_id="spa",device_id="device")
        self.light=NS(platform="spaclient",config_entry_id="spa",device_id="device",unique_id="example#light_1")
        self.items={"climate.spa":self.climate,"light.spa":self.light}
        self.registry=NS(async_get=self.items.get)
        self.states={"light.spa":NS(state="off")}
        self.telemetry={"available":True,"spa_status":"fresh_high_range",
                        "spa_physical_light1":False,"spa_physical_light2":True}

    def check(self,light="light.spa"):
        r=report(self.registry,self.states,"climate.spa",light,self.telemetry)
        self.assertIs(r["authorization"],False)
        return r

    def test_mapping_agreement_and_mismatch(self):
        self.assertEqual(self.check(),{"status":"sample_match","channel":1,"reported":False,
                                      "physical":False,"authorization":False})
        self.states["light.spa"].state="on"
        self.assertEqual(self.check()["status"],"sample_mismatch")
        self.light.unique_id="example#light_2"
        self.assertEqual(self.check()["channel"],2)
        self.assertEqual(self.check()["status"],"sample_match")

    def test_group_and_other_sources_not_mapped(self):
        self.assertEqual(self.check(None)["status"],"not_mapped")
        for attribute,value in (("platform","group"),("config_entry_id","another"),
                                ("device_id","another"),("unique_id","example#light_3"),
                                ("device_id",None)):
            old=getattr(self.light,attribute)
            setattr(self.light,attribute,value)
            self.assertEqual(self.check()["status"],"source_unverified")
            setattr(self.light,attribute,old)
        self.assertEqual(self.check("switch.spa")["status"],"source_unverified")

    def test_absent_stale_and_unknown_fields_not_off(self):
        for field,value in (("available",False),("spa_status","stale_packet"),
                            ("spa_physical_light1",None),("spa_physical_light1",0)):
            old=self.telemetry[field]
            self.telemetry[field]=value
            r=self.check()
            self.assertEqual(r["status"],"packet_unavailable")
            self.assertIsNone(r["physical"])
            self.telemetry[field]=old
        self.states["light.spa"].state="unavailable"
        self.assertEqual(self.check()["status"],"entity_unavailable")

    def test_non_string_channel_identity_is_untrusted(self):
        self.light.unique_id = None
        self.assertEqual(self.check()["status"], "source_unverified")
