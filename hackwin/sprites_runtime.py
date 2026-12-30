"""Least-privilege Sprites 2 control-plane client and isolated QA runner.

The Sprites API token is a server-side secret. Never pass it to generated code,
the browser, logs, or a worker task. The API origin and version are fixed.
"""
import base64
import hashlib
import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import PurePosixPath

API_ROOT = "https://api.sprites.dev/v1"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

API_OPENER = urllib.request.build_opener(NoRedirect)

API_VERSION = "2026-12-01"
PLAYWRIGHT_IMAGE = "mcr.microsoft.com/playwright/python:v1.66.0-noble"
MAX_ARCHIVE = 4 * 1024 * 1024
MAX_OUTPUT = 10 * 1024 * 1024
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class SpritesError(RuntimeError):
    pass


class SpritesNotConfigured(SpritesError):
    pass


class SpritesClient:
    def __init__(self, token=None, timeout=45):
        self.token = token or os.environ.get("SPRITES_API_TOKEN", "")
        if not self.token or len(self.token) < 20:
            raise SpritesNotConfigured("SPRITES_API_TOKEN is not configured")
        self.timeout = timeout

    @staticmethod
    def _name(value):
        if not isinstance(value, str) or not NAME_RE.fullmatch(value):
            raise ValueError("Invalid Sprite name")
        return value

    def request(self, method, path, payload=None, max_bytes=MAX_OUTPUT):
        if method not in ("GET", "POST", "PUT", "DELETE"):
            raise ValueError("Unsupported Sprites API method")
        if not isinstance(path, str) or not path.startswith("/") or "?" in path or "#" in path:
            raise ValueError("Invalid Sprites API path")
        if not re.fullmatch(r"/[A-Za-z0-9_./{}-]+", path):
            raise ValueError("Invalid Sprites API path")
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode()
        streaming = (
            path.endswith("/exec")
            or (method == "POST" and path.endswith("/checkpoints"))
            or (method == "POST" and path.endswith("/fork"))
            or (method == "PUT" and "/services/" in path)
            or (method == "POST" and path == "/service-grants")
        )
        request = urllib.request.Request(
            API_ROOT + path,
            data=body,
            method=method,
            headers={
                "Authorization": "Bearer " + self.token,
                "Sprites-Api-Version": API_VERSION,
                "Accept": "application/x-ndjson" if streaming else "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with API_OPENER.open(request, timeout=self.timeout) as response:  # nosec B310 - fixed HTTPS Sprites API origin
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise SpritesError("Sprites API response exceeded the size limit")
        except urllib.error.HTTPError as exc:
            # Do not include response bodies: they may contain provider details.
            raise SpritesError(f"Sprites API rejected the operation (HTTP {exc.code})") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise SpritesError("Sprites API is temporarily unreachable") from None
        if not raw:
            return {}
        text = raw.decode("utf-8", errors="replace").strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            events = []
            for line in text.splitlines():
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        events.append(event)
                except json.JSONDecodeError:
                    continue
            if not events:
                raise SpritesError("Sprites API returned an invalid response")
            errors = [e for e in events if e.get("type") == "error" or e.get("error")]
            if errors:
                raise SpritesError("Sprites API operation failed")
            if path.endswith("/exec"):
                stdout, stderr, final = [], [], {}
                for event in events:
                    kind = event.get("type")
                    data = event.get("data", "")
                    if kind == "stdout":
                        if event.get("encoding") == "base64":
                            try:
                                data = base64.b64decode(data, validate=True).decode("utf-8", errors="replace")
                            except (ValueError, TypeError):
                                raise SpritesError("Sprites exec returned invalid stdout") from None
                        stdout.append(str(data))
                    elif kind == "stderr":
                        if event.get("encoding") == "base64":
                            try:
                                data = base64.b64decode(data, validate=True).decode("utf-8", errors="replace")
                            except (ValueError, TypeError):
                                raise SpritesError("Sprites exec returned invalid stderr") from None
                        stderr.append(str(data))
                    elif kind == "exec":
                        final = event
                if not final:
                    raise SpritesError("Sprites exec did not return a final exit status")
                final["stdout"] = "".join(stdout)
                final["stderr"] = "".join(stderr)
                return final
            return events[-1]

    def get_sprite(self, sprite):
        self._name(sprite)
        return self.request("GET", f"/sprites/{sprite}")

    def list_service_grants(self):
        result = self.request("GET", "/service-grants")
        return result.get("data", []) if isinstance(result, dict) else []

    def list_checkpoints(self, sprite):
        self._name(sprite)
        result = self.request("GET", f"/sprites/{sprite}/checkpoints")
        return result if isinstance(result, list) else []

    def list_services(self, sprite):
        self._name(sprite)
        result = self.request("GET", f"/sprites/{sprite}/services")
        return result.get("data", {}) if isinstance(result, dict) else {}

    def list_sprites(self):
        result = self.request("GET", "/sprites")
        return result.get("sprites", []) if isinstance(result, dict) else []

    def create_sprite(self, name, image_url, labels, ephemeral=False, services=None):
        self._name(name)
        if image_url not in (PLAYWRIGHT_IMAGE, "python:3.11-slim-bookworm"):
            raise ValueError("Unapproved Sprite image")
        if not isinstance(labels, list) or not labels or any(
            not isinstance(x, str) or not re.fullmatch(r"[a-z0-9-]{1,48}", x) for x in labels
        ):
            raise ValueError("Invalid Sprite labels")
        config = {
            "auto_idle": True,
            "ephemeral_disk": bool(ephemeral),
            "max_cpus": 2,
            "max_disk_gb": 20,
            "max_ram_gb": 4,
            "image_url": image_url,
        }
        payload = {
            "name": name,
            "labels": labels,
            "config": config,
            "services": services or {},
            "start": True,
            "url_settings": {"auth": "sprite"},
        }
        return self.request("POST", "/sprites", payload)

    def set_service(self, sprite, service_name, port, argv, description, env=None):
        self._name(sprite)
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?", service_name):
            raise ValueError("Invalid service name")
        if not isinstance(port, int) or not 1024 <= port <= 65535:
            raise ValueError("Invalid service port")
        if not isinstance(argv, list) or not argv or any(not isinstance(x, str) for x in argv):
            raise ValueError("Invalid service command")
        return self.request(
            "PUT",
            f"/sprites/{sprite}/services/{service_name}",
            {
                "description": description[:500],
                "endpoint": {"port": port},
                "process": {"argv": argv, "cwd": "/opt/hackwin", "env": env or {}},
                "restart": "always",
                "stop_grace_ms": 10000,
            },
        )

    def update_sprite_labels(self, sprite, add_labels=None, remove_labels=None):
        self._name(sprite)
        add_labels = add_labels or []
        remove_labels = remove_labels or []
        for label in add_labels + remove_labels:
            if not isinstance(label, str) or not re.fullmatch(r"[a-z0-9-]{1,48}", label):
                raise ValueError("Invalid Sprite label")
        return self.request(
            "PUT", f"/sprites/{sprite}",
            {"add_labels": add_labels, "remove_labels": remove_labels},
        )

    def get_network_policy(self, sprite):
        self._name(sprite)
        return self.request("GET", f"/sprites/{sprite}/policy/network")

    def set_network_policy(self, sprite, rules):
        self._name(sprite)
        if not isinstance(rules, list) or not rules:
            raise ValueError("Network policy must contain at least one rule")
        return self.request(
            "POST", f"/sprites/{sprite}/policy/network", {"rules": rules}
        )

    def checkpoint(self, sprite, comment):
        self._name(sprite)
        return self.request(
            "POST", f"/sprites/{sprite}/checkpoints", {"comment": comment[:200]}
        )

    def fork(self, source, checkpoint_id, name, ephemeral=True):
        self._name(source)
        self._name(name)
        if not isinstance(checkpoint_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", checkpoint_id):
            raise ValueError("Invalid checkpoint identifier")
        return self.request(
            "POST",
            f"/sprites/{source}/fork",
            {
                "id": checkpoint_id,
                "new_sprite_name": name,
                "ephemeral_disk": bool(ephemeral),
            },
        )

    def create_service_grant(self, grant_id, service_name, source_label, target_label):
        for value in (grant_id, service_name, source_label, target_label):
            if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value):
                raise ValueError("Invalid service grant field")
        return self.request(
            "POST",
            "/service-grants",
            {
                "id": grant_id,
                "service_name": service_name,
                "description": "Hackathon Win: narrowly scoped Builder-to-Tester service access",
                "source": {"labels_all": [source_label]},
                "target": {"labels_all": [target_label]},
            },
        )

    def exec(self, sprite, argv, env=None, timeout_ms=600000):
        self._name(sprite)
        if not isinstance(argv, list) or not argv or len(argv) > 64 or any(
            not isinstance(x, str) or len(x) > 2_000_000 for x in argv
        ):
            raise ValueError("Invalid Sprite command")
        if env is not None and (
            not isinstance(env, dict) or len(env) > 16 or any(
                not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", k) or not isinstance(v, str) or len(v) > 6_000_000
                for k, v in env.items()
            )
        ):
            raise ValueError("Invalid Sprite environment")
        return self.request(
            "POST",
            f"/sprites/{sprite}/exec",
            {
                "argv": argv,
                "env": env or {},
                "timeout_ms": min(max(int(timeout_ms), 1000), 600000),
                "max_output_bytes": MAX_OUTPUT,
                "stream": True,
            },
        )

    def delete_sprite(self, sprite):
        self._name(sprite)
        return self.request("DELETE", f"/sprites/{sprite}")


def make_project_archive(files):
    if not isinstance(files, dict) or not 1 <= len(files) <= 40:
        raise ValueError("Project must contain 1–40 files")
    buffer = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            path = PurePosixPath(name)
            if (
                not isinstance(name, str)
                or path.is_absolute()
                or not path.parts
                or any(part in ("", ".", "..") or part.startswith(".") for part in path.parts)
                or not isinstance(content, str)
            ):
                raise ValueError("Unsafe project file path")
            raw = content.encode("utf-8")
            total += len(raw)
            if len(raw) > 100_000 or total > 2_000_000:
                raise ValueError("Project archive exceeds the size limit")
            info = zipfile.ZipInfo(path.as_posix())
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    result = buffer.getvalue()
    if len(result) > MAX_ARCHIVE:
        raise ValueError("Compressed project archive exceeds the size limit")
    return result


def run_remote_qa(files, template, checkpoint_id, evidence_dir):
    """Run Playwright through a private Builder→Tester service grant on an ephemeral fork."""
    client = SpritesClient(timeout=630)
    template = client._name(template)
    builder = client._name(os.environ.get("SPRITES_BUILDER_SPRITE", ""))
    shared_token = os.environ.get("SPRITES_WORKER_SHARED_TOKEN", "")
    if len(shared_token) < 32:
        raise SpritesNotConfigured("SPRITES_WORKER_SHARED_TOKEN is not configured")
    archive = make_project_archive(files)
    digest = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    worker = "hw-test-" + uuid.uuid4().hex[:12]
    created = False
    report = None
    try:
        # The fork inherits the template's private test-runner service and hw-tester label.
        client.fork(template, checkpoint_id, worker, ephemeral=True)
        created = True
        task = {
            "archive_b64": base64.b64encode(archive).decode("ascii"),
            "code_digest": digest,
        }
        bridge = client.exec(
            builder,
            ["python3", "/opt/hackwin/sprite_builder_bridge.py"],
            {
                "HW_TASK_B64": base64.b64encode(json.dumps(task, separators=(",", ":")).encode()).decode("ascii"),
                "HW_TESTER_URL": f"http://test-runner--{worker}.sprite.internal/run",
                "HW_WORKER_TOKEN": shared_token,
            },
        )
        stdout = bridge.get("stdout", "") if isinstance(bridge, dict) else ""
        if isinstance(stdout, list):
            stdout = "".join(str(x) for x in stdout)
        if not isinstance(stdout, str) or not stdout.strip():
            raise SpritesError("Builder bridge returned no Tester result")
        try:
            report = json.loads(stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            raise SpritesError("Builder bridge returned an invalid Tester report") from None
        if (
            bridge.get("exit_status", 0) != 0
            or report.get("code_digest") != digest
            or not isinstance(report.get("fails"), list)
            or report.get("passed") is not (not report.get("fails"))
        ):
            raise SpritesError("Tester evidence did not match the submitted code")
        evidence = report.pop("evidence_b64", "")
        if not evidence:
            raise SpritesError("Tester returned no screenshot evidence")
        if evidence:
            raw = base64.b64decode(evidence, validate=True)
            if len(raw) > 6 * 1024 * 1024:
                raise SpritesError("Tester evidence exceeded the size limit")
            os.makedirs(evidence_dir, mode=0o700, exist_ok=True)
            if os.path.islink(evidence_dir):
                raise SpritesError("Evidence directory must not be a symbolic link")
            target = os.path.join(evidence_dir, "playwright-evidence.zip")
            temporary_path = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=evidence_dir, prefix=".evidence-", delete=False
                ) as handle:
                    temporary_path = handle.name
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary_path, target)
                temporary_path = None
            finally:
                if temporary_path and os.path.exists(temporary_path):
                    os.unlink(temporary_path)
            with zipfile.ZipFile(io.BytesIO(raw)) as evidence_zip:
                names = set(evidence_zip.namelist())
                if names != {"mobile.jpg", "tablet.jpg", "desktop.jpg", "app.log"} or evidence_zip.testzip():
                    raise SpritesError("Tester screenshot archive failed integrity validation")
            report["evidence_sha256"] = hashlib.sha256(raw).hexdigest()
        return report
    finally:
        if created:
            try:
                client.delete_sprite(worker)
            except SpritesError:
                if report is not None:
                    report["cleanup_warning"] = "Ephemeral Tester cleanup failed; remove the hw-test Sprite before the next run."
                elif __import__("sys").exc_info()[0] is None:
                    raise SpritesError("Ephemeral Tester cleanup failed; inspect Sprites inventory.")
