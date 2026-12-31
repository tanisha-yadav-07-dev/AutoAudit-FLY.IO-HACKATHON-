"""Encrypted central key store. Master key is supplied only via VAULT_KEY."""

import base64
import binascii
import json
import os
import re
from pathlib import Path

from cryptography.fernet import Fernet

CATALOG = {
    "anthropic": (
        "https://api.anthropic.com",
        "x-api-key",
        "",
        "AI + web search",
        "spends API credit",
        "console.anthropic.com; use a spend limit",
    ),
    "openai": (
        "https://api.openai.com",
        "authorization",
        "Bearer ",
        "AI + web search",
        "spends API credit",
        "platform.openai.com; use a project key and budget",
    ),
    "gemini": (
        "https://generativelanguage.googleapis.com",
        "x-goog-api-key",
        "",
        "AI + web search",
        "spends Google AI Studio API quota",
        "aistudio.google.com; create an API key and review usage limits",
    ),
    "resend": (
        "https://api.resend.com",
        "authorization",
        "Bearer ",
        "email",
        "sends email as you",
        "resend.com; choose sending-only access",
    ),
    "stripe": (
        "https://api.stripe.com",
        "authorization",
        "Bearer ",
        "payments",
        "test payments only here",
        "dashboard.stripe.com; use test mode",
    ),
    "supabase": (
        None,
        "apikey",
        "",
        "database",
        "publishable/anon access; database RLS remains mandatory",
        "project settings; use a publishable key or legacy anon key, never service_role",
    ),
}


def path():
    return Path(os.environ.get("VAULT_PATH", Path.home() / ".hackwin" / "vault.enc"))


def _fernet():
    key = os.environ.get("VAULT_KEY", "")
    if not key:
        raise RuntimeError("VAULT_KEY is not configured")
    try:
        return Fernet(key.encode())
    except Exception as exc:
        raise RuntimeError("VAULT_KEY is invalid") from exc


def host_allowed(name, host):
    if name not in CATALOG or not isinstance(host, str):
        return False
    fixed = CATALOG[name][0]
    if fixed is not None:
        return host == fixed
    if name != "supabase":
        return False
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(host)
        return (
            parsed.scheme == "https"
            and parsed.hostname is not None
            and re.fullmatch(r"[a-z0-9]{20}\.supabase\.co", parsed.hostname) is not None
            and parsed.port is None
            and parsed.username is None
            and parsed.password is None
            and parsed.path in ("", "/")
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def _valid_supabase_key(key):
    if key.startswith("sb_publishable_") and len(key) >= 24:
        return True
    parts = key.split(".")
    if len(parts) != 3:
        return False
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return isinstance(claims, dict) and claims.get("role") == "anon"
    except (ValueError, TypeError, binascii.Error):
        return False


def load():
    p = path()
    if not p.exists():
        return {}
    if p.is_symlink():
        raise RuntimeError("Vault path must not be a symlink")
    try:
        raw = _fernet().decrypt(p.read_bytes())
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("invalid vault")
        for name, record in data.items():
            if name == "_settings":
                if (
                    not isinstance(record, dict)
                    or record.get("provider") not in ("anthropic", "openai", "gemini")
                    or not isinstance(record.get("model"), str)
                    or re.fullmatch(r"[A-Za-z0-9._-]{1,120}", record["model"]) is None
                ):
                    raise ValueError("invalid LLM selection")
                continue
            if (
                name not in CATALOG
                or not isinstance(record, dict)
                or not isinstance(record.get("key"), str)
                or not host_allowed(name, record.get("host"))
                or (
                    record.get("model") is not None
                    and (
                        not isinstance(record.get("model"), str)
                        or re.fullmatch(r"[A-Za-z0-9._-]{1,120}", record["model"]) is None
                    )
                )
            ):
                raise ValueError("invalid provider record")
        return data
    except Exception as exc:
        raise RuntimeError("Vault could not be decrypted or parsed") from exc


def _save(data):
    token = _fernet().encrypt(json.dumps(data, separators=(",", ":")).encode())
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(target.parent, 0o700)
    tmp = target.with_name(target.name + ".tmp-" + str(os.getpid()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(token)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
        os.chmod(target, 0o600)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def connect(name, key, host=None, model=None):
    if name not in CATALOG:
        raise ValueError("Provider is not supported")
    base = CATALOG[name][0]
    if not key or not isinstance(key, str) or len(key) > 4096:
        raise ValueError("A valid provider key is required")
    if name in ("anthropic", "openai", "gemini") and (
        not isinstance(model, str)
        or re.fullmatch(r"[A-Za-z0-9._-]{1,120}", model) is None
    ):
        raise ValueError("Choose a valid model identifier")
    if name == "stripe" and not key.startswith(("sk_test_", "rk_test_")):
        raise ValueError("Only Stripe test keys are accepted")
    if name == "supabase":
        if not host_allowed(name, host):
            raise ValueError(
                "Use the exact HTTPS project URL: https://PROJECTREF.supabase.co"
            )
        if not _valid_supabase_key(key):
            raise ValueError(
                "Only a Supabase publishable key or legacy anon JWT is accepted"
            )
        base = host.rstrip("/")
    data = {**load(), name: {"key": key, "host": base}}
    if model is not None and name in ("anthropic", "openai", "gemini"):
        data[name]["model"] = model
        data["_settings"] = {"provider": name, "model": model}
    _save(data)


def select_llm(provider, model):
    if (
        provider not in ("anthropic", "openai", "gemini")
        or not isinstance(model, str)
        or re.fullmatch(r"[A-Za-z0-9._-]{1,120}", model) is None
    ):
        raise ValueError("Invalid LLM selection")
    data = load()
    if provider not in data:
        raise ValueError("Connect this provider before selecting it")
    data[provider]["model"] = model
    data["_settings"] = {"provider": provider, "model": model}
    _save(data)
