"""Focused tests for owner-only Google OIDC session validation."""
import base64
import hashlib
import hmac
import json
import os
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
import google_auth


def b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def jwt_for(private_key, claims, kid="test-key"):
    header = {"alg": "RS256", "kid": kid, "typ": "JWT"}
    first = b64(json.dumps(header, separators=(",", ":")).encode())
    second = b64(json.dumps(claims, separators=(",", ":")).encode())
    signed = (first + "." + second).encode("ascii")
    signature = private_key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    return first + "." + second + "." + b64(signature)


class GoogleAuthTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "HW_SESSION_KEY": "test-session-key-that-is-at-least-32-bytes",
            "GOOGLE_CLIENT_ID": "client-id.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_REDIRECT_URI": "https://hack-win.fly.dev/auth/google/callback",
            "HW_GOOGLE_OWNER_EMAIL": "owner@example.com",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_configuration_requires_all_google_values(self):
        with patch.dict(os.environ, {"GOOGLE_CLIENT_SECRET": ""}):
            ready, missing = google_auth.configuration()
        self.assertFalse(ready)
        self.assertIn("GOOGLE_CLIENT_SECRET", missing)

    def test_signed_session_rejects_tampering_and_expiry(self):
        now = int(time.time())
        good = google_auth._signed_payload({
            "sub": "google-subject", "email": "owner@example.com",
            "csrf": "csrf-token", "sid": "s" * 32, "auth": "google",
            "iat": now, "exp": now + 60,
        })
        self.assertEqual(google_auth.read_session(good)["sub"], "google-subject")
        self.assertIsNone(google_auth.read_session(good + "x"))
        expired = google_auth._signed_payload({
            "sub": "google-subject", "email": "owner@example.com",
            "csrf": "csrf-token", "sid": "s" * 32, "auth": "google",
            "iat": now - 120, "exp": now - 1,
        })
        self.assertIsNone(google_auth.read_session(expired))

    def test_session_requires_exact_owner_email(self):
        now = int(time.time())
        token = google_auth._signed_payload({
            "sub": "google-subject", "email": "attacker@example.com",
            "csrf": "csrf-token", "sid": "s" * 32, "auth": "google",
            "iat": now, "exp": now + 60,
        })
        self.assertIsNone(google_auth.read_session(token))

    def test_google_id_token_signature_and_claims(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": os.environ["GOOGLE_CLIENT_ID"],
            "sub": "google-subject",
            "email": "owner@example.com",
            "email_verified": True,
            "nonce": "nonce-from-state",
            "iat": now,
            "exp": now + 300,
        }
        token = jwt_for(private_key, claims)
        with patch.object(google_auth, "_jwks", return_value={"test-key": public_key}):
            identity = google_auth._verify_google_id_token(token, "nonce-from-state")
            self.assertEqual(identity["email"], "owner@example.com")
            wrong_nonce = dict(claims, nonce="wrong")
            with self.assertRaises(google_auth.AuthError):
                google_auth._verify_google_id_token(jwt_for(private_key, wrong_nonce), "nonce-from-state")
            wrong_audience = dict(claims, aud="attacker-client")
            with self.assertRaises(google_auth.AuthError):
                google_auth._verify_google_id_token(jwt_for(private_key, wrong_audience), "nonce-from-state")
            wrong_email = dict(claims, email="attacker@example.com")
            with self.assertRaises(google_auth.AuthError):
                google_auth._verify_google_id_token(jwt_for(private_key, wrong_email), "nonce-from-state")

    def test_cookie_parser_does_not_match_cookie_name_prefix(self):
        headers = {"Cookie": "__Host-hw_session_evil=bad; other=x; __Host-hw_session=valid"}
        self.assertEqual(google_auth.cookie_value(headers, "__Host-hw_session"), "valid")


if __name__ == "__main__":
    unittest.main()
