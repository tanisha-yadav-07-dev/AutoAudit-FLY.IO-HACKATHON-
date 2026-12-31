"""Google OIDC authentication for the single-owner Hack Win workspace.

No Google access token is persisted or exposed to the browser. The application
accepts only a verified Google ID token for the configured owner email.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_EXCHANGE_URL = "https://oauth2.googleapis.com/token"  # nosec B105 - fixed public OAuth endpoint, not a credential
CERTS_ENDPOINT = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
SESSION_TTL = 20 * 60
STATE_TTL = 5 * 60
MAX_RESPONSE = 64 * 1024
_jwks_lock = threading.Lock()
_jwks_cache = {"expires": 0, "keys": {}}


class AuthError(Exception):
    """Safe authentication failure; callers must not expose provider details."""


def _b64e(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(value):
    if not isinstance(value, str) or len(value) > 16384:
        raise AuthError("Invalid token")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:
        raise AuthError("Invalid token") from exc


def _json_segment(value):
    try:
        result = json.loads(_b64d(value))
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise AuthError("Invalid token") from exc
    if not isinstance(result, dict):
        raise AuthError("Invalid token")
    return result


def _key():
    value = os.environ.get("HW_SESSION_KEY", "")
    if len(value) < 32:
        raise AuthError("Authentication is not configured")
    return value.encode("utf-8")


def configuration():
    """Return (ready, missing variable names); never return secret values."""
    required = {
        "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        "GOOGLE_REDIRECT_URI": os.environ.get("GOOGLE_REDIRECT_URI", ""),
        "HW_GOOGLE_OWNER_EMAIL": os.environ.get("HW_GOOGLE_OWNER_EMAIL", ""),
        "HW_SESSION_KEY": os.environ.get("HW_SESSION_KEY", ""),
    }
    missing = [name for name, value in required.items() if not value]
    if len(required["HW_SESSION_KEY"]) < 32 and "HW_SESSION_KEY" not in missing:
        missing.append("HW_SESSION_KEY (at least 32 characters)")
    redirect = required["GOOGLE_REDIRECT_URI"]
    if redirect and not redirect.startswith("https://"):
        missing.append("GOOGLE_REDIRECT_URI (must use HTTPS)")
    email = required["HW_GOOGLE_OWNER_EMAIL"].strip().lower()
    if email and ("@" not in email or len(email) > 254):
        missing.append("HW_GOOGLE_OWNER_EMAIL (must be a valid email)")
    return not missing, missing


def _signed_payload(payload):
    raw = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64e(hmac.new(_key(), raw.encode(), hashlib.sha256).digest())
    return raw + "." + signature


def _verify_signed(value):
    try:
        raw, signature = value.split(".", 1)
        expected = _b64e(hmac.new(_key(), raw.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise AuthError("Invalid signature")
        payload = _json_segment(raw)
        now = int(time.time())
        if not isinstance(payload.get("exp"), int) or payload["exp"] < now:
            raise AuthError("Expired token")
        if not isinstance(payload.get("iat"), int) or payload["iat"] > now + 60:
            raise AuthError("Invalid issue time")
        return payload
    except (ValueError, AttributeError) as exc:
        raise AuthError("Invalid token") from exc


def create_login():
    ready, _ = configuration()
    if not ready:
        raise AuthError("Authentication is not configured")
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = _b64e(secrets.token_bytes(48))
    challenge = _b64e(hashlib.sha256(verifier.encode()).digest())
    now = int(time.time())
    state_cookie = _signed_payload({
        "state": state, "nonce": nonce, "verifier": verifier,
        "iat": now, "exp": now + STATE_TTL,
    })
    params = {
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return AUTH_ENDPOINT + "?" + urlencode(params), state_cookie


def _fetch_json(url, data=None):
    body = urlencode(data).encode("ascii") if data is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urlopen(request, timeout=8) as response:  # nosec B310 - callers use fixed Google HTTPS endpoints only
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise AuthError("Provider response too large")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise AuthError("Invalid provider response")
        return value
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError("Identity provider is unavailable") from exc


def _jwks():
    now = time.time()
    with _jwks_lock:
        if _jwks_cache["expires"] > now and _jwks_cache["keys"]:
            return _jwks_cache["keys"]
        data = _fetch_json(CERTS_ENDPOINT)
        keys = {}
        for item in data.get("keys", []):
            if (
                isinstance(item, dict) and item.get("kty") == "RSA"
                and item.get("use") == "sig" and item.get("alg") in (None, "RS256")
                and isinstance(item.get("kid"), str)
            ):
                try:
                    n = int.from_bytes(_b64d(item["n"]), "big")
                    e = int.from_bytes(_b64d(item["e"]), "big")
                    keys[item["kid"]] = rsa.RSAPublicNumbers(e, n).public_key()
                except (AuthError, KeyError, TypeError, ValueError):
                    continue
        if not keys:
            raise AuthError("Identity provider keys unavailable")
        _jwks_cache["keys"] = keys
        _jwks_cache["expires"] = now + 3600
        return keys


def _verify_google_id_token(token, expected_nonce):
    if not isinstance(token, str) or len(token) > 16384:
        raise AuthError("Invalid identity token")
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Invalid identity token")
    header = _json_segment(parts[0])
    claims = _json_segment(parts[1])
    if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
        raise AuthError("Unsupported identity token")
    key = _jwks().get(header["kid"])
    if key is None:
        with _jwks_lock:
            _jwks_cache["expires"] = 0
        key = _jwks().get(header["kid"])
    if key is None:
        raise AuthError("Unknown identity key")
    signing_input = (parts[0] + "." + parts[1]).encode("ascii")
    try:
        key.verify(_b64d(parts[2]), signing_input, padding.PKCS1v15(), hashes.SHA256())
    except Exception as exc:
        raise AuthError("Invalid identity signature") from exc

    now = int(time.time())
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if (
        claims.get("iss") not in ISSUERS
        or os.environ["GOOGLE_CLIENT_ID"] not in audiences
        or (len(audiences) > 1 and claims.get("azp") != os.environ["GOOGLE_CLIENT_ID"])
        or not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now
        or not isinstance(claims.get("iat"), (int, float))
        or claims["iat"] > now + 60 or now - claims["iat"] > 3600
        or claims["exp"] - claims["iat"] > 3600
        or not hmac.compare_digest(str(claims.get("nonce", "")), expected_nonce)
        or claims.get("email_verified") is not True
        or not isinstance(claims.get("sub"), str) or not claims["sub"]
    ):
        raise AuthError("Identity claims rejected")
    email = str(claims.get("email", "")).strip().lower()
    owner = os.environ.get("HW_GOOGLE_OWNER_EMAIL", "").strip().lower()
    if not owner or not hmac.compare_digest(email, owner):
        raise AuthError("Account is not authorized")
    return {"sub": claims["sub"], "email": email}


def complete_login(code, state, state_cookie):
    ready, _ = configuration()
    if not ready or not isinstance(code, str) or not code or len(code) > 4096:
        raise AuthError("Invalid login response")
    pending = _verify_signed(state_cookie)
    if not hmac.compare_digest(str(pending.get("state", "")), str(state or "")):
        raise AuthError("OAuth state mismatch")
    token_data = _fetch_json(GOOGLE_TOKEN_EXCHANGE_URL, {
        "code": code,
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
        "grant_type": "authorization_code",
        "code_verifier": pending["verifier"],
    })
    identity = _verify_google_id_token(token_data.get("id_token"), pending["nonce"])
    now = int(time.time())
    session = {
        "sub": identity["sub"], "email": identity["email"],
        "csrf": secrets.token_urlsafe(32), "auth": "google",
        "sid": secrets.token_urlsafe(32), "iat": now, "exp": now + SESSION_TTL,
    }
    return _signed_payload(session), session["csrf"]


def read_session(cookie_value):
    if not cookie_value:
        return None
    try:
        payload = _verify_signed(cookie_value)
        owner = os.environ.get("HW_GOOGLE_OWNER_EMAIL", "").strip().lower()
        if (
            payload.get("auth") != "google"
            or not isinstance(payload.get("sub"), str)
            or not isinstance(payload.get("csrf"), str)
            or not hmac.compare_digest(str(payload.get("email", "")).lower(), owner)
        ):
            return None
        return payload
    except AuthError:
        return None


def cookie_value(headers, name):
    prefix = name + "="
    for part in headers.get("Cookie", "").split(";"):
        item = part.strip()
        if item.startswith(prefix):
            return item[len(prefix):]
    return ""
