import secrets
import unittest

from auth_security import (
    LoginRateLimiter,
    hash_password,
    valid_password_hash,
    verify_password,
    verify_shared_password,
)


class AuthSecurityTests(unittest.TestCase):
    def test_scrypt_hash_verifies_and_is_salted(self):
        password = secrets.token_urlsafe(32)
        first = hash_password(password)
        second = hash_password(password)
        self.assertNotEqual(first, second)
        self.assertTrue(valid_password_hash(first))
        self.assertTrue(verify_password(password, first))
        self.assertFalse(verify_password("wrong-password-value", first))

    def test_password_hash_rejects_short_password(self):
        with self.assertRaises(ValueError):
            hash_password("too-short")

    def test_malformed_or_unsupported_hash_fails_closed(self):
        for encoded in ("", "plain-text-password", "scrypt$999999999$8$1$00$00"):
            self.assertFalse(valid_password_hash(encoded))
            self.assertFalse(verify_password("a-long-enough-password", encoded))

    def test_shared_app_password_verification(self):
        password = secrets.token_urlsafe(32)
        self.assertTrue(verify_shared_password(password, password))
        self.assertFalse(verify_shared_password("wrong-password-value-123456", password))
        self.assertFalse(verify_shared_password("too-short", password))
        self.assertFalse(verify_shared_password(None, password))
        self.assertFalse(verify_shared_password(password, ""))

    def test_login_rate_limiter_sliding_window(self):
        limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
        self.assertTrue(limiter.allow("203.0.113.1", now=100))
        self.assertTrue(limiter.allow("203.0.113.1", now=101))
        self.assertFalse(limiter.allow("203.0.113.1", now=102))
        self.assertTrue(limiter.allow("203.0.113.1", now=161))

    def test_login_rate_limiter_isolates_keys(self):
        limiter = LoginRateLimiter(max_attempts=1, window_seconds=60)
        self.assertTrue(limiter.allow("203.0.113.1", now=100))
        self.assertFalse(limiter.allow("203.0.113.1", now=101))
        self.assertTrue(limiter.allow("203.0.113.2", now=101))
