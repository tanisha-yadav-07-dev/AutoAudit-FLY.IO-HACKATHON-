"""Live tests against YOUR app on 127.0.0.1 only. Never accepts a remote host."""

import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def hit(port, path="/", data=None):
    start = time.time()
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/{path.lstrip(chr(47))}",
        data,
        {"content-type": "application/json"},
    )
    try:
        r = OPENER.open(req, timeout=10)
    except urllib.error.HTTPError as e:
        r = e
    except OSError:
        return 0, {}, "", [], time.time() - start
    body = r.read(100000).decode(errors="replace")
    return (
        r.status,
        r.headers,
        body,
        r.headers.get_all("set-cookie") or [],
        time.time() - start,
    )


def run(port, replay=None):
    status, headers, _, cookies, _ = hit(port)
    if status == 0:
        raise RuntimeError("App is not running on that port")
    fails = [
        "missing header " + h
        for h in (
            "content-security-policy",
            "x-content-type-options",
            "referrer-policy",
        )
        if not headers.get(h)
    ]
    fails += [
        "cookie lacks " + flag
        for c in cookies
        for flag in ("httponly", "secure", "samesite")
        if flag not in c.lower()
    ]
    fails += [
        "exposed " + p
        for p in ("/.env", "/.git/config", "/brain.db")
        if hit(port, p)[0] == 200
    ]
    if "Traceback" in hit(port, "/%00'\"<x>")[2]:
        fails.append("error page leaks a stack trace")
    with ThreadPoolExecutor(100) as pool:
        load = list(pool.map(lambda _: hit(port), range(100)))
    bad = sum(1 for r in load if r[0] == 0 or r[0] >= 500)
    if bad:
        fails.append(f"{bad}/100 concurrent requests failed")
    report = {"fails": fails, "slowest_seconds": round(max(r[4] for r in load), 2)}
    if (
        replay
    ):  # like Burp Repeater: same POST 5 times; you judge whether duplicates are OK
        report["replay_statuses"] = [hit(port, replay, b"{}")[0] for _ in range(5)]
    return report
