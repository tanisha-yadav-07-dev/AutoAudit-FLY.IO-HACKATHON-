"""Fail-closed Cloudflare Turnstile verification for public sign-in."""
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_RESPONSE = 16_384


def verify_signup(token, hostname):
    """Redeem a single-use signup token and bind it to action + exact hostname."""
    secret = os.environ.get("HW_TURNSTILE_SECRET_KEY", "")
    if (
        not isinstance(token, str)
        or not token
        or len(token) > 2048
        or not isinstance(hostname, str)
        or not hostname
        or not secret
    ):
        return False

    body = urlencode({"secret": secret, "response": token}).encode("ascii")
    request = Request(
        SITEVERIFY_URL,
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=8) as response:  # nosec B310 - fixed Cloudflare HTTPS endpoint only
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return False
        result = json.loads(raw)
        return (
            isinstance(result, dict)
            and result.get("success") is True
            and result.get("action") == "signup"
            and result.get("hostname") == hostname
        )
    except (OSError, ValueError, TypeError):
        # Siteverify outage, timeout, invalid JSON, or upstream failure: fail closed.
        return False
