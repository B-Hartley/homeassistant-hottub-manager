import unittest,tempfile,json
from pathlib import Path
from zipfile import ZipFile
from scripts.build_observer_preview import build

class PackageTests(unittest.TestCase):
    def fixture(self,root):
        c=root/"custom_components"/"hottub_manager"
        c.mkdir(parents=True)
        (c/"manifest.json").write_text(json.dumps({"domain":"hottub_manager","version":"0.1.0-test"}))
        (c/"version.py").write_text('VERSION = "0.1.0-test"\n')
        (c/"__init__.py").write_text("")
        (c/"private.txt").write_text("excluded")
        (c/"brand").mkdir()
        (c/"brand"/"icon.png").write_bytes(b"fixture")
        (c/"brand"/"icon@2x.png").write_bytes(b"fixture")
        (c/"brand"/"private.png").write_bytes(b"excluded")
        (root/"www").mkdir()
        (root/"www"/"hottub-manager-card.js").write_text('const HOTTUB_MANAGER_CARD_VERSION = "0.1.0-test";\n')
        (c/"www").mkdir()
        (c/"www"/"hottub-manager-card.js").write_bytes((root/"www"/"hottub-manager-card.js").read_bytes())
        (root/"docs").mkdir()
        for name in ("observer-install.md", "actions.md", "supervised-command.md", "quality-review.md"):
            (root/"docs"/name).write_text("")
        return c
    def test_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.fixture(root)
            p=build(root)
            with ZipFile(p) as z:
                self.assertIn("custom_components/hottub_manager/manifest.json",z.namelist())
                self.assertIn("docs/actions.md", z.namelist())
                self.assertIn("docs/supervised-command.md", z.namelist())
                self.assertIn("docs/quality-review.md", z.namelist())
                self.assertIn("custom_components/hottub_manager/version.py",z.namelist())
                self.assertIn("www/hottub-manager-card.js",z.namelist())
                self.assertIn("custom_components/hottub_manager/www/hottub-manager-card.js",z.namelist())
                self.assertIn("custom_components/hottub_manager/brand/icon.png",z.namelist())
                self.assertIn("custom_components/hottub_manager/brand/icon@2x.png",z.namelist())
                self.assertNotIn("custom_components/hottub_manager/brand/private.png",z.namelist())
                self.assertNotIn("custom_components/hottub_manager/private.txt",z.namelist())
            first=p.read_bytes()
            self.assertEqual(first,build(root).read_bytes())
    def test_reject_python_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            c=self.fixture(root)
            (c/"version.py").write_text('VERSION = "different"\n')
            with self.assertRaisesRegex(AssertionError,"Python version mismatch"):
                build(root)
    def test_reject_card_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.fixture(root)
            (root/"www"/"hottub-manager-card.js").write_text('const HOTTUB_MANAGER_CARD_VERSION = "different";\n')
            with self.assertRaisesRegex(AssertionError,"Card version mismatch"):
                build(root)

    def test_reject_bundled_card_drift(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            c=self.fixture(root)
            (c/"www"/"hottub-manager-card.js").write_text("different")
            with self.assertRaisesRegex(AssertionError,"Bundled card differs"):
                build(root)
