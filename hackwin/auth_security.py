"""Password hashing and bounded login request throttling."""
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

_SCRYPT_N = 1 << 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_DK_BYTES = 32
_MAX_PASSWORD_BYTES = 1024


def verify_shared_password(candidate, expected):
    """Constant-time verification for a high-entropy shared app password."""
    if not isinstance(candidate, str) or not isinstance(expected, str):
        return False
    try:
        candidate_bytes = candidate.encode("utf-8")
        expected_bytes = expected.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if not 24 <= len(candidate_bytes) <= _MAX_PASSWORD_BYTES:
        return False
    if not 24 <= len(expected_bytes) <= _MAX_PASSWORD_BYTES:
        return False
    return hmac.compare_digest(candidate_bytes, expected_bytes)


def hash_password(password):
    if not isinstance(password, str) or len(password) < 24:
        raise ValueError("Admin password must contain at least 24 characters")
    raw = password.encode("utf-8")
    if len(raw) > _MAX_PASSWORD_BYTES:
        raise ValueError("Admin password is too long")
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.scrypt(raw, salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_DK_BYTES, maxmem=64 * 1024 * 1024)
    return "scrypt$" + str(_SCRYPT_N) + "$" + str(_SCRYPT_R) + "$" + str(_SCRYPT_P) + "$" + salt.hex() + "$" + digest.hex()


def verify_password(password, encoded):
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    raw = password.encode("utf-8")
    if not raw or len(raw) > _MAX_PASSWORD_BYTES:
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        if algorithm != "scrypt" or (int(n), int(r), int(p)) != (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if len(salt) != _SALT_BYTES or len(expected) != _DK_BYTES:
            return False
        actual = hashlib.scrypt(raw, salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_DK_BYTES, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, OverflowError):
        return False


def valid_password_hash(encoded):
    if not isinstance(encoded, str):
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        salt = bytes.fromhex(salt_hex)
        digest = bytes.fromhex(digest_hex)
        return (
            algorithm == "scrypt"
            and (int(n), int(r), int(p)) == (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
            and len(salt) == _SALT_BYTES
            and len(digest) == _DK_BYTES
        )
    except (ValueError, TypeError):
        return False



class LoginRateLimiter:
    """Per-process sliding-window limiter; persistent lockout is enforced separately."""
    def __init__(self, max_attempts=10, window_seconds=60, max_keys=8192):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self.events = {}
        self.lock = threading.Lock()

    def allow(self, key, now=None):
        if not isinstance(key, str) or not key:
            return False
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self.lock:
            if len(self.events) >= self.max_keys and key not in self.events:
                for old_key in list(self.events):
                    queue = self.events[old_key]
                    while queue and queue[0] <= cutoff:
                        queue.popleft()
                    if not queue:
                        self.events.pop(old_key, None)
                    if len(self.events) < self.max_keys:
                        break
                if len(self.events) >= self.max_keys:
                    return False
            queue = self.events.setdefault(key, deque())
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if len(queue) >= self.max_attempts:
                return False
            queue.append(current)
            return True
