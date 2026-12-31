"""Single encrypted model-key vault. No third-party service credentials are supported."""

import json
import os
import re
from pathlib import Path

from cryptography.fernet import Fernet


def path():
    return Path(os.environ.get("VAULT_PATH", Path.home() / ".hackwin" / "vault.enc"))


def _fernet():
    key = os.environ.get("VAULT_KEY", "")
    if not key:
        raise RuntimeError("Server-side encryption is not configured")
    try:
        return Fernet(key.encode())
    except Exception as exc:
        raise RuntimeError("Server-side encryption is invalid") from exc


def detect_provider(key):
    if not isinstance(key, str) or not 20 <= len(key) <= 4096:
        raise ValueError("Enter a valid model API key")
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("AIza"):
        return "gemini"
    if key.startswith("sk-"):
        return "openai"
    raise ValueError("This key format is not supported. Use an OpenAI, Anthropic, or Gemini API key.")


def _read():
    target = path()
    if not target.exists():
        return None
    if target.is_symlink():
        raise RuntimeError("Encrypted key file must not be a symlink")
    try:
        raw = _fernet().decrypt(target.read_bytes())
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("invalid key record")
        # New format contains exactly one model credential. Legacy third-party
        # provider records are intentionally ignored and removed on next save.
        if data.get("kind") == "model-key":
            provider, key, model = data.get("provider"), data.get("key"), data.get("model")
            if provider not in ("openai", "anthropic", "gemini") or not isinstance(key, str) or not isinstance(model, str):
                raise ValueError("invalid model key record")
            if detect_provider(key) != provider:
                raise ValueError("model key provider mismatch")
            return {"provider": provider, "key": key, "model": model}
        return None
    except Exception as exc:
        raise RuntimeError("Encrypted model key could not be read") from exc


def load_model_key():
    return _read()


def save_model_key(provider, key, model):
    if provider not in ("openai", "anthropic", "gemini") or detect_provider(key) != provider:
        raise ValueError("Model key provider mismatch")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._-]{2,100}", model):
        raise ValueError("Invalid model selection")
    payload = {"kind": "model-key", "provider": provider, "key": key, "model": model}
    encrypted = _fernet().encrypt(json.dumps(payload, separators=(",", ":")).encode())
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if target.parent.is_symlink():
        raise RuntimeError("Encrypted key directory must not be a symlink")
    os.chmod(target.parent, 0o700)
    tmp = target.with_name(target.name + ".tmp-" + str(os.getpid()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encrypted)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
        os.chmod(target, 0o600)
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def clear_model_key():
    target = path()
    if target.is_symlink():
        raise RuntimeError("Encrypted key file must not be a symlink")
    try:
        target.unlink()
    except FileNotFoundError:
        pass
