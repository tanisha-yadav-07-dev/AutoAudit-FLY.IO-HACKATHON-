"""Private Builder-to-Tester bridge. Runs only inside a labeled Builder Sprite."""
import base64
import json
import re
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

OPENER = urllib.request.build_opener(NoRedirect)

def main():
    url = __import__("os").environ.get("HW_TESTER_URL", "")
    token = __import__("os").environ.get("HW_WORKER_TOKEN", "")
    encoded = __import__("os").environ.get("HW_TASK_B64", "")
    if not re.fullmatch(r"http://test-runner--[a-z0-9-]{1,63}\.sprite\.internal/run", url):
        raise SystemExit("invalid private tester service address")
    if len(token) < 32 or len(encoded) > 6_000_000:
        raise SystemExit("invalid task credentials or payload")
    try:
        payload = base64.b64decode(encoded, validate=True)
        task = json.loads(payload)
        if not isinstance(task, dict) or set(task) != {"archive_b64", "code_digest"}:
            raise ValueError("invalid task schema")
    except (ValueError, TypeError, json.JSONDecodeError):
        raise SystemExit("invalid test task") from None
    request = urllib.request.Request(
        url,
        data=json.dumps(task, separators=(",", ":")).encode(),
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with OPENER.open(request, timeout=620) as response:  # nosec B310 - strict private .sprite.internal URL allowlist
            raw = response.read(9 * 1024 * 1024 + 1)
            if len(raw) > 9 * 1024 * 1024:
                raise ValueError("tester response too large")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise SystemExit("private Tester service failed") from None
    result = json.loads(raw)
    if not isinstance(result, dict) or not isinstance(result.get("fails"), list):
        raise SystemExit("invalid Tester result")
    print(json.dumps(result, separators=(",", ":")))

if __name__ == "__main__":
    main()
