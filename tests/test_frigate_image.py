import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import prepare_frigate_image as kit
from scripts.prepare_frigate_evidence import blob_hash


class FrigateOverlayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.checkout=self.root/"upstream"
        self.checkout.mkdir()
        self.config=self.root/"private.json"
        self.config.write_text(json.dumps({
            "mqtt":{"enabled":True,"topic_prefix":"site/frigate","password":"not-for-build"},
            "cameras":{"Camera":{"enabled":True,"detect":{"enabled":True},
                "objects":{"track":["person"]},
                "zones":{"Zone":{"enabled":True,"objects":["person"]}}}},
            "classification":{"custom":{"Lid":{"enabled":True,"threshold":.8,
                "state_config":{"interval":20,"cameras":{"Camera":{"crop":[0,0,1,1]}}}}}}
        }))
        self.out=self.root/"context"
        self.base="ghcr.io/blakeblackshear/frigate@sha256:"+"a"*64
        self.files={name:"# base "+name+"\n" for name in kit.HASHES}
        for name,content in self.files.items():
            path=self.checkout/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(content)
        self.original={name:blob_hash(content.encode()) for name,content in self.files.items()}
        self.changes={name:"# patched "+name+"\n" for name in self.files if name!="frigate/camera/state.py"}
        self.changes[kit.HELPER]=(Path(__file__).resolve().parents[1]/"scripts/frigate_evidence_producer.py").read_text()+(
            "\nTARGET_CAMERA='Camera'\nTARGET_MODEL='Lid'\nTARGET_ZONE='Zone'\n")

    def build(self,**kwargs):
        args={"checkout":self.checkout,"config_json":self.config,"output":self.out,
            "base":self.base,"camera":"Camera","model":"Lid","zone":"Zone"}
        with patch.object(kit,"HASHES",self.original),patch.object(kit,"prepare",return_value=self.changes):
            return kit.create_context(**(args|kwargs))

    def test_context_contains_only_overlay_and_safe_metadata(self):
        metadata=self.build()
        self.assertFalse(metadata["physical_acceptance"])
        self.assertEqual(metadata["base_image"],self.base)
        self.assertEqual(metadata["configuration_check"]["mqtt_topics"]["people"],
                         "site/frigate/Camera/zone/Zone/htm_evidence")
        expected={"Dockerfile","verify_sources.py","manifest.json",".dockerignore"}|{
            "overlay/"+name for name in self.changes}
        actual={p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()}
        self.assertEqual(actual,expected)
        for p in self.out.rglob("*"):
            if p.is_file():
                self.assertNotIn("not-for-build",p.read_text())
        docker=(self.out/"Dockerfile").read_text()
        self.assertEqual(docker.count("FROM "+self.base),2)
        self.assertIn("RUN python3 /tmp/htm_verify_sources.py base",docker)
        self.assertIn("RUN python3 /tmp/htm_verify_sources.py overlay",docker)
        self.assertIn("COPY --from=checked /opt/frigate/"+kit.HELPER,docker)
        self.assertNotIn("ENTRYPOINT",docker)
        self.assertNotIn("CMD ",docker)
        for name,content in self.files.items():
            self.assertEqual((self.checkout/name).read_text(),content)
        self.assertFalse((self.checkout/kit.HELPER).exists())

    def test_reject_mutable_or_injected_base(self):
        for value in ("ghcr.io/blakeblackshear/frigate:stable",self.base+"\nRUN bad",
                      "example.org/frigate@sha256:"+"a"*64):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.build(base=value)
            self.assertFalse(self.out.exists())

    def test_reject_existing_or_nested_context(self):
        self.out.mkdir()
        marker=self.out/"keep"
        marker.write_text("unchanged")
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(marker.read_text(),"unchanged")
        with self.assertRaises(ValueError):
            self.build(output=self.checkout/"context")

    def test_config_and_source_failures_do_not_create_context(self):
        with self.assertRaises(ValueError):
            self.build(zone="Wrong")
        self.assertFalse(self.out.exists())
        args=(self.checkout,self.config,self.out,self.base,"Camera","Lid","Zone")
        with patch.object(kit,"prepare",side_effect=ValueError("source differs")):
            with self.assertRaisesRegex(ValueError,"source differs"):
                kit.create_context(*args)
        self.assertFalse(self.out.exists())
        self.changes["unexpected.py"]="pass"
        with self.assertRaisesRegex(ValueError,"inventory"):
            self.build()
        self.assertFalse(self.out.exists())

    def test_generated_verifier_rejects_modified_base_and_overlay(self):
        with patch.object(kit,"SOURCE_ROOT",str(self.checkout)):
            self.build()
        verify=self.out/"verify_sources.py"
        def check(mode):
            return subprocess.run([sys.executable,str(verify),mode],capture_output=True,text=True)
        self.assertEqual(check("base").returncode,0)
        name=next(iter(self.original))
        (self.checkout/name).write_text("changed")
        self.assertNotEqual(check("base").returncode,0)
        (self.checkout/name).write_text(self.files[name])
        helper=self.checkout/kit.HELPER
        helper.parent.mkdir(parents=True,exist_ok=True)
        helper.write_text("pass")
        self.assertNotEqual(check("base").returncode,0)
        helper.unlink()
        for name,content in self.changes.items():
            p=self.checkout/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(content)
        self.assertEqual(check("overlay").returncode,0)
        (self.checkout/kit.HELPER).write_text("pass")
        self.assertNotEqual(check("overlay").returncode,0)
