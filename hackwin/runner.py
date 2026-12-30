"""Narrow privileged supervisor: Unix socket only, no secrets, fixed app command."""

import grp
import json
import os
import re
import shutil
import signal
import socket
import socketserver

# The runner uses fixed argv only; no shell and no caller-supplied executable.
import subprocess  # nosec B404
import threading
import time
from pathlib import Path

WORKSPACE = Path(os.environ.get("WORKSPACE", "/data/workspace")).resolve()
SOCKET_PATH = os.environ.get("RUNNER_SOCKET", "/run/hw-runner.sock")
LOCK = threading.RLock()
PROCESSES = {}


def set_project_access(active_hid=None):
    for child in WORKSPACE.iterdir():
        if child.is_symlink() or not child.is_dir():
            continue
        os.chmod(child, 0o755 if child.name == active_hid else 0o700)


def stop_process(hid):
    with LOCK:
        process = PROCESSES.pop(hid, None)
    if process:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=3)
    set_project_access()
    return True


def status(hid):
    with LOCK:
        process = PROCESSES.get(hid)
        if process is None:
            return "stopped"
        if process.poll() is None:
            return "running"
    stop_process(hid)
    return "stopped"


def start_process(hid, token):
    if not re.fullmatch(r"[0-9a-f]{8}", str(hid)):
        raise ValueError("Invalid project id")
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise ValueError("Invalid short-lived grant")
    if status(hid) == "running":
        raise ValueError("Test run is already running")
    requested_folder = WORKSPACE / hid
    if requested_folder.is_symlink():
        raise ValueError("Project folder cannot be a symlink")
    folder = requested_folder.resolve()
    if folder.parent != WORKSPACE or not folder.is_dir():
        raise ValueError("Project folder is invalid")
    app = folder / "app.py"
    if app.is_symlink() or not app.is_file():
        raise ValueError("Project must contain a regular app.py entry point")
    tools = {
        name: shutil.which(name) for name in ("setpriv", "prlimit", "env", "python")
    }
    if not all(tools.values()):
        raise RuntimeError("Required process isolation tools are unavailable")
    command = [
        tools["setpriv"],
        "--reuid=nobody",
        "--regid=nogroup",
        "--clear-groups",
        "--no-new-privs",
        tools["prlimit"],
        "--cpu=300",
        "--as=536870912",
        "--nofile=64",
        "--nproc=32",
        "--fsize=104857600",
        "--",
        tools["env"],
        "-i",
        "PATH=" + os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME=/tmp",
        "PORT=3000",
        "GATEWAY_URL=http://127.0.0.1:8787",
        "GATEWAY_TOKEN=" + token,
        tools["python"],
        "app.py",
    ]
    try:
        with socket.create_connection(("127.0.0.1", 3000), timeout=0.2):
            raise ValueError("Port 3000 is already in use")
    except OSError:
        pass
    set_project_access(hid)
    try:
        # Command is a fixed executable chain; the project id only selects a validated app.py.
        process = subprocess.Popen(  # nosec B603
            command,
            cwd=str(folder),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except OSError:
        set_project_access()
        raise RuntimeError("Could not launch the isolated project process") from None
    with LOCK:
        PROCESSES[hid] = process
    deadline = time.time() + 10
    while time.time() < deadline:
        if process.poll() is not None:
            stop_process(hid)
            raise RuntimeError("Generated app exited before opening port 3000")
        try:
            with socket.create_connection(("127.0.0.1", 3000), timeout=0.2):
                return process.pid
        except OSError:
            time.sleep(0.2)
    stop_process(hid)
    raise RuntimeError("Generated app did not open port 3000 within 10 seconds")


def dispatch(data):
    action, hid = data.get("action"), data.get("hid")
    if not isinstance(hid, str) or not re.fullmatch(r"[0-9a-f]{8}", hid):
        raise ValueError("Invalid project id")
    if action == "status":
        return {"status": status(hid)}
    if action == "stop":
        stop_process(hid)
        return {"status": "stopped"}
    if action == "start":
        return {"status": "running", "pid": start_process(hid, data.get("token"))}
    raise ValueError("Unsupported supervisor action")


class Handler(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(10)

    def handle(self):
        raw = self.rfile.readline(4097)
        if not raw or len(raw) > 4096 or not raw.endswith(b"\n"):
            return self.reply({"error": "Invalid request"})
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise TypeError("Invalid request")
            result = dispatch(data)
            self.reply({"ok": True, **result})
        except (ValueError, TypeError, RuntimeError, OSError) as exc:
            self.reply({"ok": False, "error": str(exc)[:160]})

    def reply(self, value):
        self.wfile.write(json.dumps(value).encode() + b"\n")


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16

    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def create_server():
    try:
        os.unlink(SOCKET_PATH)
    except FileNotFoundError:
        pass
    server = Server(SOCKET_PATH, Handler)
    gid = grp.getgrnam("pwuser").gr_gid
    os.chown(SOCKET_PATH, 0, gid)
    # Only the web service's group can connect; nobody and other users are denied.
    os.chmod(SOCKET_PATH, 0o660)  # nosec B103
    return server


def serve():
    server = create_server()
    try:
        server.serve_forever()
    finally:
        server.server_close()
        for hid in list(PROCESSES):
            stop_process(hid)
        try:
            os.unlink(SOCKET_PATH)
        except FileNotFoundError:
            pass


if __name__ == "__main__":
    serve()
