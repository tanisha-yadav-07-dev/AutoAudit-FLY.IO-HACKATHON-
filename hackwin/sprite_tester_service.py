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
import subprocess  # nosec B404 - child argv is fixed, shell is never invoked, and the child is resource-limited
import sys
import tempfile
import threading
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
            os.chmod(temp, 0o700)
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": temp,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PORT": "3000",
            "HW_BIND": "127.0.0.1",
        }
        setpriv = shutil.which("setpriv")
        prlimit = shutil.which("prlimit")
        if not prlimit or (os.geteuid() == 0 and not setpriv):
            raise RuntimeError("required process isolation utilities are unavailable")
        command = []
        if os.geteuid() == 0:
            command.extend([
                setpriv, "--reuid=65534", "--regid=65534",
                "--clear-groups", "--no-new-privs",
            ])
        command.extend([
            prlimit, "--cpu=90", "--as=1500000000",
            "--fsize=20000000", "--nofile=64", "--nproc=64",
            "--", sys.executable, "app.py",
        ])
        log_path = os.path.join(evidence, "app.log")
        with open(log_path, "wb") as log_handle:
            proc = subprocess.Popen(  # nosec B603 - fixed argv, no shell, clean env, bounded child process
                command,
            cwd=temp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            close_fds=True,
            start_new_session=True,
        )
            try:
                app_ready = True
                try:
                    wait_ready(proc)
                except RuntimeError:
                    app_ready = False
                    report["fails"].append("generated app failed to start or did not bind to the required local port")
                if app_ready:
                    import clicker
                    import qa
                    try:
                        report.update(qa.run(3000))
                        report["fails"].extend(clicker.run(3000))
                    except Exception:  # noqa: BLE001 - generated app failures must become a failed report
                        report["fails"].append("HTTP smoke tests could not complete")
                from playwright.sync_api import Error as PlaywrightError
                from playwright.sync_api import sync_playwright
                with sync_playwright() as p:
                    browser = p.chromium.launch()
                    for width, label in ((375, "mobile"), (768, "tablet"), (1440, "desktop")):
                        page = browser.new_page(
                            viewport={"width": width, "height": 900},
                            service_workers="block",
                        )
                        page.route(
                            "**/*",
                            lambda route: route.continue_()
                            if route.request.url.startswith("http://127.0.0.1:3000/")
                            else route.abort(),
                        )
                        page.on(
                            "pageerror",
                            lambda _error, current=label: report["fails"].append(
                                f"browser page error at {current}"
                            ),
                        )
                        if app_ready:
                            try:
                                page.goto(
                                    "http://127.0.0.1:3000/",
                                    wait_until="networkidle",
                                    timeout=15000,
                                )
                            except PlaywrightError:
                                report["fails"].append(f"page did not load at {label}")
                                page.set_content("<main><h1>Local application did not load</h1></main>")
                        else:
                            page.set_content("<main><h1>Generated application failed to start</h1></main>")
                        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                            report["fails"].append(f"horizontal overflow at {label}")
                        page.screenshot(
                            path=os.path.join(evidence, label + ".jpg"),
                            full_page=True,
                            type="jpeg",
                            quality=65,
                        )
                        report["screenshots"].append(label + ".jpg")
                        page.close()
                    browser.close()
                report["passed"] = not report["fails"]
            finally:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait(timeout=3)
                    except ProcessLookupError:
                        pass
                    except (OSError, subprocess.TimeoutExpired):
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                            proc.wait(timeout=3)
                        except (OSError, subprocess.TimeoutExpired, ProcessLookupError):
                            proc.kill()
                            proc.wait(timeout=3)
                log_handle.flush()
                log_handle.close()
            # Keep only the final 64 KiB of generated-app output in the evidence archive.
        with open(log_path, "rb+") as handle:
            handle.seek(0, os.SEEK_END)
            log_size = handle.tell()
            if log_size > 65536:
                handle.seek(-65536, os.SEEK_END)
                tail = handle.read(65536)
                handle.seek(0)
                handle.write(tail)
                handle.truncate()
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name in report["screenshots"] + ["app.log"]:
                bundle.write(os.path.join(evidence, name), name)
        if len(output.getvalue()) > 6 * 1024 * 1024:
            raise ValueError("evidence bundle exceeds limit")
        report["evidence_b64"] = base64.b64encode(output.getvalue()).decode("ascii")
        return report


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
        token_path = os.environ.get("HW_WORKER_CREDENTIAL_PATH", "/opt/hackwin/private/worker.key")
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
                raise TypeError("invalid payload")
            encoded = payload.get("archive_b64")
            digest = payload.get("code_digest")
            if not isinstance(encoded, str) or not isinstance(digest, str):
                raise TypeError("invalid task")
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
        except Exception:  # noqa: BLE001 - suppress all untrusted task exceptions from HTTP responses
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
