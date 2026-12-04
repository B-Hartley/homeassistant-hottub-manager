import unittest,tempfile,json
from pathlib import Path
from zipfile import ZipFile
from scripts.build_observer_preview import build

class PackageTests(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            c=root/"custom_components"/"hottub_manager"
            c.mkdir(parents=True)
            (c/"manifest.json").write_text(json.dumps({"domain":"hottub_manager"}))
            (c/"__init__.py").write_text("")
            (c/"private.txt").write_text("excluded")
            (root/"www").mkdir()
            (root/"www"/"hottub-manager-card.js").write_text("")
            (root/"docs").mkdir()
            (root/"docs"/"observer-install.md").write_text("")
            p=build(root)
            with ZipFile(p) as z:
                self.assertIn("custom_components/hottub_manager/manifest.json",z.namelist())
                self.assertIn("www/hottub-manager-card.js",z.namelist())
                self.assertNotIn("custom_components/hottub_manager/private.txt",z.namelist())
            first=p.read_bytes()
            self.assertEqual(first,build(root).read_bytes())
