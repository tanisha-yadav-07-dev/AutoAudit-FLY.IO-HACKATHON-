import io
import json
import unittest
import zipfile
from unittest.mock import patch

import sprites_runtime


class SpritesRuntimeTests(unittest.TestCase):
    def test_api_origin_and_version_are_fixed(self):
        self.assertEqual(sprites_runtime.API_ROOT, "https://api.sprites.dev/v1")
        self.assertEqual(sprites_runtime.API_VERSION, "2026-12-01")

    def test_missing_token_fails_closed(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(sprites_runtime.SpritesNotConfigured):
                sprites_runtime.SpritesClient()

    def test_invalid_sprite_name_rejected(self):
        with patch.dict("os.environ", {"SPRITES_API_TOKEN": "x" * 32}):
            client = sprites_runtime.SpritesClient()
            with self.assertRaises(ValueError):
                client._name("../unsafe")

    def test_image_allowlist_rejects_arbitrary_registry(self):
        with patch.dict("os.environ", {"SPRITES_API_TOKEN": "x" * 32}):
            client = sprites_runtime.SpritesClient()
            with self.assertRaises(ValueError):
                client.create_sprite("safe-worker", "https://attacker.invalid/image", ["hw-worker"])

    def test_project_archive_rejects_traversal(self):
        with self.assertRaises(ValueError):
            sprites_runtime.make_project_archive({"../evil.py": "print(1)"})

    def test_project_archive_is_valid_zip(self):
        raw = sprites_runtime.make_project_archive({"app.py": "print('ok')", "README.md": "test"})
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(set(archive.namelist()), {"app.py", "README.md"})

    def test_grant_fields_are_validated_before_request(self):
        with patch.dict("os.environ", {"SPRITES_API_TOKEN": "x" * 32}):
            client = sprites_runtime.SpritesClient()
            with self.assertRaises(ValueError):
                client.create_service_grant("grant", "test-runner", "builder", "../target")


if __name__ == "__main__":
    unittest.main()
