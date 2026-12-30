"""Playwright worker for a private Sprites service or one-shot exec.

Only accepts bounded source archives. Runs generated app.py in the isolated Sprite,
with no inherited credentials, bounded resources, and browser requests restricted
to localhost. The service endpoint must remain private and be protected by HMAC.
"""
import base64
import hashlib
import hmac
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath

MAX_BODY = 6 * 1024 * 1024
MAX_FILES = 40
MAX_UNPACKED = 2_000_000
PORT = 8090


def safe_extract(raw, destination):
    if len(raw) > MAX_BODY:
        raise ValueError("archive too large")
    total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        items = archive.infolist()
        if not 1 <= len(items) <= MAX_FILES:
            raise ValueError("invalid file count")
        for item in items:
            path = PurePosixPath(item.filename)
            mode = item.external_attr >> 16
            if (
                path.is_absolute()
                or not path.parts
                or any(part in ("", ".", "..") or part.startswith(".") for part in path.parts)
                or (mode & 0o170000) == 0o120000
                or item.file_size > 100_000
            ):
                raise ValueError("unsafe archive entry")
            total += item.file_size
            if total > MAX_UNPACKED:
                raise ValueError("archive expands beyond limit")
            target = Path(destination).joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, open(target, "xb") as output:
                shutil.copyfileobj(source, output, 64 * 1024)
            os.chmod(target, 0o600)
    app = Path(destination) / "app.py"
    if app.is_symlink() or not app.is_file():
        raise ValueError("app.py entry point required")


def wait_ready(proc, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("generated app exited before becoming ready")
        try:
            with socket.create_connection(("127.0.0.1", 3000), timeout=0.4):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("generated app did not become ready")


def limit_child():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (90, 90))
        resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))
        resource.setrlimit(resource.RLIMIT_FSIZE, (20_000_000, 20_000_000))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        if hasattr(resource, "RLIMIT_NPROC"):
            resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))
        os.setsid()
        if os.geteuid() == 0:
            os.setgid(65534)
            os.setuid(65534)
    except (ImportError, OSError, ValueError):
        pass


def run_project(archive_b64=None, expected=None):
    archive_b64 = archive_b64 if archive_b64 is not None else os.environ.get("HW_PROJECT_ARCHIVE_B64", "")
    expected = expected if expected is not None else os.environ.get("HW_EXPECTED_CODE_DIGEST", "")
    if len(archive_b64) > 6_000_000 or not expected or len(expected) != 64:
        raise ValueError("missing or oversized task")
    raw = base64.b64decode(archive_b64, validate=True)
    report = {"fails": [], "screenshots": [], "code_digest": expected}
    with tempfile.TemporaryDirectory(prefix="hw-test-") as temp:
        evidence = os.path.join(temp, "evidence")
        os.mkdir(evidence, 0o700)
        safe_extract(raw, temp)
        source_files = {}
        for path in Path(temp).rglob("*"):
            if path.is_file() and path.name != "evidence":
                rel = path.relative_to(temp).as_posix()
                if rel.endswith((".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".sql", ".md")):
                    source_files[rel] = path.read_text(errors="replace")
        actual = hashlib.sha256(json.dumps(source_files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if not hmac.compare_digest(actual, expected):
            raise ValueError("source digest mismatch")
        if os.geteuid() == 0:
            for path in sorted(Path(temp).rglob("*"), reverse=True):
                os.chown(path, 65534, 65534)
                os.chmod(path, 0o755 if path.is_dir() else 0o644)
            os.chown(temp, 65534, 65534)
            os.chmod(temp, 0o755)
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": temp,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PORT": "3000",
            "HW_BIND": "127.0.0.1",
        }
        proc = subprocess.Popen(  # nosec B603 - fixed argv, no shell, clean env, bounded child process
            [sys.executable, "app.py"],
            cwd=temp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            preexec_fn=limit_child if os.name == "posix" else None,
        )
        try:
            wait_ready(proc)
            import qa
            import clicker
            report.update(qa.run(3000))
            report["fails"].extend(clicker.run(3000))
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for width, label in ((375, "mobile"), (768, "tablet"), (1440, "desktop")):
                    page = browser.new_page(viewport={"width": width, "height": 900}, service_workers="block")
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith("http://127.0.0.1:3000/") else route.abort())
                    page.goto("http://127.0.0.1:3000/", wait_until="networkidle", timeout=15000)
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                        report["fails"].append("horizontal overflow at %s" % label)
                    page.screenshot(path=os.path.join(evidence, label + ".jpg"), full_page=True, type="jpeg", quality=65)
                    report["screenshots"].append(label + ".jpg")
                    page.close()
                browser.close()
            report["passed"] = not report["fails"]
            import io as _io
            output = _io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
                for name in report["screenshots"]:
                    bundle.write(os.path.join(evidence, name), name)
            if len(output.getvalue()) > 6 * 1024 * 1024:
                raise ValueError("evidence bundle exceeds limit")
            report["evidence_b64"] = base64.b64encode(output.getvalue()).decode("ascii")
            return report
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=3)
                except Exception:
                    try:
                        proc.kill()
                    except OSError:
                        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "HackathonWinTester"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Never log headers, task bodies, or archive contents.
        print("tester request", self.command, self.path[:32], flush=True)

    def do_POST(self):
        if self.path != "/run":
            self.send_error(404)
            return
        token_path = os.environ.get("HW_WORKER_TOKEN_FILE", "/opt/hackwin/private/worker.token")
        try:
            with open(token_path, "r", encoding="utf-8") as handle:
                expected = handle.read().strip()
        except OSError:
            expected = ""
        supplied = self.headers.get("Authorization", "")
        if not expected or not hmac.compare_digest(supplied, "Bearer " + expected):
            self.send_error(401)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if size <= 0 or size > MAX_BODY or self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
            self.send_error(413)
            return
        try:
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("invalid payload")
            encoded = payload.get("archive_b64")
            digest = payload.get("code_digest")
            if not isinstance(encoded, str) or not isinstance(digest, str):
                raise ValueError("invalid task")
            with self.server.run_lock:
                result = run_project(encoded, digest)
            body = json.dumps(result, separators=(",", ":")).encode()
            if len(body) > 9 * 1024 * 1024:
                raise ValueError("evidence too large")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            self.send_error(400, "Tester could not complete the run")

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        body = b'{"status":"ready","engine":"playwright"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)  # nosec B104 - private Sprite service protected by service grant and HMAC
    server.daemon_threads = True
    server.run_lock = threading.Lock()
    server.serve_forever()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    elif "--run" in sys.argv:
        print(json.dumps(run_project(), separators=(",", ":")))
    else:
        raise SystemExit("use --serve or --run")
