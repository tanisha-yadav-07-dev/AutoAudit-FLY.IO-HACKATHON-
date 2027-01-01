import json
import os
import unittest
from unittest.mock import patch

import turnstile


class _Response:
    def __init__(self, value):
        self.value = json.dumps(value).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _limit):
        return self.value


class TurnstileSignupTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"HW_TURNSTILE_SECRET_KEY": "test-secret"})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    @patch("turnstile.urlopen")
    def test_accepts_success_for_exact_signup_action_and_hostname(self, mocked):
        mocked.return_value = _Response({
            "success": True, "action": "signup", "hostname": "hack-win.fly.dev"
        })
        self.assertTrue(turnstile.verify_signup("fresh-token", "hack-win.fly.dev"))
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, turnstile.SITEVERIFY_URL)
        self.assertEqual(mocked.call_args.kwargs["timeout"], 8)

    @patch("turnstile.urlopen")
    def test_rejects_wrong_action(self, mocked):
        mocked.return_value = _Response({
            "success": True, "action": "login", "hostname": "hack-win.fly.dev"
        })
        self.assertFalse(turnstile.verify_signup("fresh-token", "hack-win.fly.dev"))

    @patch("turnstile.urlopen")
    def test_rejects_wrong_hostname(self, mocked):
        mocked.return_value = _Response({
            "success": True, "action": "signup", "hostname": "evil.example"
        })
        self.assertFalse(turnstile.verify_signup("fresh-token", "hack-win.fly.dev"))

    @patch("turnstile.urlopen", side_effect=TimeoutError)
    def test_fails_closed_on_siteverify_failure(self, _mocked):
        self.assertFalse(turnstile.verify_signup("fresh-token", "hack-win.fly.dev"))

    @patch("turnstile.urlopen")
    def test_rejects_missing_secret_without_network_call(self, mocked):
        with patch.dict(os.environ, {"HW_TURNSTILE_SECRET_KEY": ""}):
            self.assertFalse(turnstile.verify_signup("fresh-token", "hack-win.fly.dev"))
        mocked.assert_not_called()

    def test_rejects_invalid_token_shape(self):
        self.assertFalse(turnstile.verify_signup("", "hack-win.fly.dev"))
        self.assertFalse(turnstile.verify_signup("x" * 2049, "hack-win.fly.dev"))


if __name__ == "__main__":
    unittest.main()
