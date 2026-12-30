"""Root-only integration check for the isolated runner; run in CI with sudo."""

import grp
import json
import os
import pwd
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path
from unittest.mock import patch

import runner


def request(path, payload):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(10)
        client.connect(path)
        client.sendall(json.dumps(payload).encode() + b"\n")
        response = client.makefile("rb").readline(4096)
    return json.loads(response)


def main():
    if os.geteuid() != 0:
        print("SKIP: privileged runner integration requires root")
        return 0
    if shutil.which("setpriv") is None or shutil.which("prlimit") is None:
        raise RuntimeError("setpriv and prlimit are required")
    try:
        grp.getgrnam("pwuser")
    except KeyError:
        subprocess.run(["groupadd", "--system", "pwuser"], check=True)

    with tempfile.TemporaryDirectory(prefix="hw-runner-test-") as tmp:
        root = Path(tmp)
        workspace = root / "workspace"
        root.chmod(0o755)
        workspace.mkdir()
        workspace.chmod(0o755)
        active = workspace / "a1b2c3d4"
        other = workspace / "b1c2d3e4"
        active.mkdir()
        other.mkdir()
        app = active / "app.py"
        app.write_text(
            "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
            "class H(BaseHTTPRequestHandler):\n"
            " def do_GET(self):\n"
            "  self.send_response(200); self.end_headers(); self.wfile.write(b'runner-ok')\n"
            "HTTPServer(('127.0.0.1', 3000), H).serve_forever()\n",
            encoding="utf-8",
        )
        app.chmod(0o644)
        (other / "secret.txt").write_text("other-project", encoding="utf-8")
        (other / "secret.txt").chmod(0o644)
        socket_path = str(root / "runner.sock")
        with (
            patch.object(runner, "WORKSPACE", workspace),
            patch.object(runner, "SOCKET_PATH", socket_path),
        ):
            server = runner.create_server()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                sock_stat = os.stat(socket_path)
                assert stat.S_IMODE(sock_stat.st_mode) == 0o660
                assert sock_stat.st_gid == grp.getgrnam("pwuser").gr_gid
                os.environ["VAULT_KEY"] = "must-not-be-in-child"
                os.environ["HW_ADMIN_PASSWORD"] = "must-not-be-in-child"
                result = request(
                    socket_path,
                    {"action": "start", "hid": "a1b2c3d4", "token": "t" * 48},
                )
                assert result["ok"] and result["status"] == "running"
                pid = result["pid"]
                assert os.stat(f"/proc/{pid}").st_uid == pwd.getpwnam("nobody").pw_uid
                environ = Path(f"/proc/{pid}/environ").read_bytes()
                assert b"VAULT_KEY=" not in environ
                assert b"HW_ADMIN_PASSWORD=" not in environ
                assert b"GATEWAY_TOKEN=" in environ
                assert stat.S_IMODE(active.stat().st_mode) == 0o755
                assert stat.S_IMODE(other.stat().st_mode) == 0o700

                check = subprocess.run(
                    [
                        "setpriv",
                        "--reuid=nobody",
                        "--regid=nogroup",
                        "--clear-groups",
                        "--no-new-privs",
                        sys.executable,
                        "-c",
                        "open(" + repr(str(other / "secret.txt")) + ").read()",
                    ],
                    capture_output=True,
                    check=False,
                )
                assert check.returncode != 0, (
                    "nobody could read another project's files"
                )
                with urllib.request.urlopen(
                    "http://127.0.0.1:3000/", timeout=3
                ) as response:
                    assert response.read() == b"runner-ok"
                stopped = request(socket_path, {"action": "stop", "hid": "a1b2c3d4"})
                assert stopped["ok"] and stopped["status"] == "stopped"
                assert stat.S_IMODE(active.stat().st_mode) == 0o700
                print("ROOT_RUNNER_ISOLATION_INTEGRATION_OK")
            finally:
                runner.stop_process("a1b2c3d4")
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
                try:
                    os.unlink(socket_path)
                except FileNotFoundError:
                    pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
