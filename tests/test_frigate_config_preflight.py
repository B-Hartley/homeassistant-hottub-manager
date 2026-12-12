import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts.prepare_frigate_evidence import validate_configuration,read_config_json


class FrigateConfigPreflightTests(unittest.TestCase):
    def setUp(self):
        self.config={
            "mqtt":{"enabled":True,"topic_prefix":"site/frigate","password":"private-value"},
            "cameras":{"ExampleCamera":{"enabled":True,"detect":{"enabled":True},
                "objects":{"track":["person","dog"]},
                "zones":{"ExampleZone":{"enabled":True,"objects":["person"]}},
                "ffmpeg":{"inputs":[{"path":"rtsp://private-user:private-password@camera"}]}}},
            "classification":{"custom":{"ExampleLid":{"enabled":True,"threshold":.8,
                "state_config":{"interval":20,"cameras":{"ExampleCamera":{"crop":[0,0,1,1]}}}}}}
        }

    def check(self,config=None):
        return validate_configuration(self.config if config is None else config,
                                      "ExampleCamera","ExampleLid","ExampleZone")

    def test_exact_topics_and_no_private_config(self):
        report=self.check()
        self.assertEqual(report["status"],"configuration_compatible")
        self.assertFalse(report["physical_acceptance"])
        self.assertEqual(report["mqtt_topics"],{
            "lid":"site/frigate/ExampleCamera/classification/ExampleLid/htm_evidence",
            "people":"site/frigate/ExampleCamera/zone/ExampleZone/htm_evidence"})
        self.assertNotIn("private",json.dumps(report))
        self.assertEqual(report["classification_interval_seconds"],20)

    def test_disabled_or_missing_mqtt_and_wildcard_prefix(self):
        for mqtt in ({},{"enabled":False,"topic_prefix":"frigate"},
                     {"enabled":True,"topic_prefix":"frigate/#"},
                     {"enabled":True,"topic_prefix":"frigate/+"}):
            with self.subTest(mqtt=mqtt):
                self.config["mqtt"]=mqtt
                with self.assertRaises(ValueError):
                    self.check()

    def test_camera_and_detection_and_person_tracking_required(self):
        for path,value in ((("enabled",),False),(("detect","enabled"),False),
                           (("objects","track"),["dog"])):
            cfg=copy.deepcopy(self.config)
            item=cfg["cameras"]["ExampleCamera"]
            for key in path[:-1]:
                item=item[key]
            item[path[-1]]=value
            with self.assertRaises(ValueError):
                self.check(cfg)

    def test_zone_must_be_unique_and_allow_people(self):
        camera=self.config["cameras"]["ExampleCamera"]
        self.config["cameras"]["OtherCamera"]=copy.deepcopy(camera)
        with self.assertRaisesRegex(ValueError,"uniquely"):
            self.check()
        del self.config["cameras"]["OtherCamera"]
        zone=camera["zones"]["ExampleZone"]
        zone["objects"]=[]
        self.check()
        zone["objects"]="person"
        self.check()
        zone["objects"]=["dog"]
        with self.assertRaises(ValueError):
            self.check()
        zone["objects"]=[]
        zone["enabled"]=False
        with self.assertRaises(ValueError):
            self.check()

    def test_model_and_camera_case_and_periodic_interval(self):
        model=self.config["classification"]["custom"]["ExampleLid"]
        state=model["state_config"]
        for interval in (None,0,31,True,"20"):
            state["interval"]=interval
            with self.assertRaises(ValueError):
                self.check()
        state["interval"]=30
        self.check()
        with self.assertRaises(ValueError):
            validate_configuration(self.config,"examplecamera","ExampleLid","ExampleZone")
        state["cameras"]={}
        with self.assertRaises(ValueError):
            self.check()
        state["cameras"]={"ExampleCamera":{"crop":[0,0,1,1]}}
        model["enabled"]=False
        with self.assertRaises(ValueError):
            self.check()

    def test_invalid_threshold_and_names(self):
        model=self.config["classification"]["custom"]["ExampleLid"]
        for threshold in (0,True,1.1,float("nan"),"0.8"):
            model["threshold"]=threshold
            with self.assertRaises(ValueError):
                self.check()
        with self.assertRaises(ValueError):
            validate_configuration(self.config,"ExampleCamera","../bad","ExampleZone")

    def test_read_config_size_and_safe_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"config.json"
            p.write_text(json.dumps(self.config))
            self.assertEqual(read_config_json(p),self.config)
            p.write_text("not json: secret")
            with self.assertRaisesRegex(ValueError,"Cannot read resolved"):
                read_config_json(p)
            with patch("scripts.prepare_frigate_evidence.MAX_CONFIG_BYTES",4):
                with self.assertRaisesRegex(ValueError,"size limit"):
                    read_config_json(p)
