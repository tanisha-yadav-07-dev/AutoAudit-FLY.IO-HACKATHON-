"""Tests for the user-owned Gemini provider integration."""
import os
import unittest
from unittest.mock import patch

import llm


class GeminiProviderTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "LLM": "gemini",
            "MODEL": "gemini-2.5-flash",
        })
        self.env.start()
        self.vault = patch("llm.vault.load", return_value={
            "gemini": {"key": "x" * 48, "host": "https://generativelanguage.googleapis.com"}
        })
        self.vault.start()

    def tearDown(self):
        self.vault.stop()
        self.env.stop()

    def test_gemini_uses_fixed_https_endpoint_and_header_key(self):
        response = {
            "candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [{"text": '{"ok":true}'}]},
            }]
        }
        with patch("llm.post", return_value=response) as post:
            result = llm.ask("Return JSON.", {"task": "test"}, web=True, skills=("security",))
        self.assertEqual(result, {"ok": True})
        url, body, headers = post.call_args.args
        self.assertEqual(
            url,
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
        )
        self.assertNotIn("x" * 48, url)
        self.assertEqual(headers["x-goog-api-key"], "x" * 48)
        self.assertEqual(body["tools"], [{"google_search": {}}])
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
        self.assertIn("Security Review", body["systemInstruction"]["parts"][0]["text"])

    def test_invalid_model_identifier_is_rejected_before_network_call(self):
        with (
            patch.dict(os.environ, {"MODEL": "gemini-2.5-flash/attacker"}),
            patch("llm.post") as post,
            self.assertRaises(ValueError),
        ):
            llm.ask("Return JSON.", {"task": "test"})
        post.assert_not_called()

    def test_incomplete_gemini_response_is_rejected(self):
        with (
            patch("llm.post", return_value={"candidates": []}),
            self.assertRaises(RuntimeError),
        ):
            llm.ask("Return JSON.", {"task": "test"})


if __name__ == "__main__":
    unittest.main()
