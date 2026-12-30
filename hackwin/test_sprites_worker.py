import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from sprite_tester_service import safe_extract


class SpriteWorkerArchiveTests(unittest.TestCase):
    def make_zip(self, entries):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for info, data in entries:
                archive.writestr(info, data)
        return output.getvalue()

    def test_valid_project_extracts(self):
        raw = self.make_zip([
            (zipfile.ZipInfo("app.py"), "print('safe')"),
            (zipfile.ZipInfo("static/index.html"), "<h1>safe</h1>"),
        ])
        with tempfile.TemporaryDirectory() as folder:
            safe_extract(raw, folder)
            self.assertEqual((Path(folder) / "app.py").read_text(), "print('safe')")
            self.assertTrue((Path(folder) / "static/index.html").is_file())

    def test_path_traversal_is_rejected(self):
        raw = self.make_zip([
            (zipfile.ZipInfo("app.py"), "print('safe')"),
            (zipfile.ZipInfo("../escape.py"), "print('escape')"),
        ])
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                safe_extract(raw, folder)
            self.assertFalse((Path(folder).parent / "escape.py").exists())

    def test_symlink_entries_are_rejected(self):
        link = zipfile.ZipInfo("app.py")
        link.create_system = 3
        link.external_attr = (0o120777 << 16)
        raw = self.make_zip([(link, "target")])
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                safe_extract(raw, folder)

    def test_missing_app_entrypoint_is_rejected(self):
        raw = self.make_zip([(zipfile.ZipInfo("README.md"), "not executable")])
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                safe_extract(raw, folder)


if __name__ == "__main__":
    unittest.main()
