"""Shared SQLite state with serialized cross-thread access."""

import hashlib
import json
import sqlite3
import threading
import time


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class Brain:
    def __init__(self, path="brain.db"):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, timeout=15, check_same_thread=False)
        self.db.execute("PRAGMA busy_timeout=15000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS facts(hid TEXT, key TEXT, val TEXT, PRIMARY KEY(hid,key));
          CREATE TABLE IF NOT EXISTS approvals(hid TEXT, gate TEXT, hash TEXT, at REAL, PRIMARY KEY(hid,gate));
          CREATE TABLE IF NOT EXISTS audit(at REAL, hid TEXT, event TEXT);
          CREATE TABLE IF NOT EXISTS permanent_ip_bans(ip TEXT PRIMARY KEY, failures INTEGER NOT NULL, banned_at REAL NOT NULL);
        """)

    def ip_banned(self, ip):
        with self.lock:
            row = self.db.execute("SELECT 1 FROM permanent_ip_bans WHERE ip=? AND banned_at>0", (ip,)).fetchone()
        return row is not None

    def record_login_failure(self, ip):
        """Count failed authentication attempts for the lifetime of this database."""
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO permanent_ip_bans(ip, failures, banned_at) VALUES(?, 1, 0) "
                "ON CONFLICT(ip) DO UPDATE SET failures=failures+1", (ip,)
            )
            self.db.execute(
                "UPDATE permanent_ip_bans SET banned_at=CASE WHEN failures>=5 AND banned_at=0 THEN ? ELSE banned_at END WHERE ip=?",
                (time.time(), ip),
            )
            row = self.db.execute("SELECT failures, banned_at FROM permanent_ip_bans WHERE ip=?", (ip,)).fetchone()
        return row[0], row[1] > 0


    def put(self, hid, key, val):
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO facts VALUES(?,?,?) ON CONFLICT(hid,key) DO UPDATE SET val=excluded.val",
                (hid, key, json.dumps(val, ensure_ascii=False)),
            )
            self.db.execute(
                "INSERT INTO audit VALUES(?,?,?)", (time.time(), hid, "put " + key)
            )

    def get(self, hid, key, default=None):
        with self.lock:
            row = self.db.execute(
                "SELECT val FROM facts WHERE hid=? AND key=?", (hid, key)
            ).fetchone()
        return json.loads(row[0]) if row else default

    def ids(self):
        with self.lock:
            return [
                r[0]
                for r in self.db.execute(
                    "SELECT hid FROM facts WHERE key='info' ORDER BY hid"
                )
            ]

    def approval_artifact(self, hid, gate):
        """Bind each approval to its upstream facts so later edits revoke it."""
        info = self.get(hid, "info")
        if gate == "register":
            return info
        idea = self.get(hid, "idea")
        if gate == "idea":
            return {"info": info, "idea": idea}
        needs = self.get(hid, "needs")
        if gate == "access":
            return {"info": info, "idea": idea, "needs": needs}
        raise ValueError("Unsupported approval gate")

    def approve(self, hid, gate, artifact):
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO approvals VALUES(?,?,?,?) ON CONFLICT(hid,gate) DO UPDATE SET hash=excluded.hash,at=excluded.at",
                (hid, gate, digest(artifact), time.time()),
            )
            self.db.execute(
                "INSERT INTO audit VALUES(?,?,?)",
                (time.time(), hid, "APPROVED " + gate),
            )

    def approved(self, hid, gate, artifact):
        with self.lock:
            row = self.db.execute(
                "SELECT hash FROM approvals WHERE hid=? AND gate=?", (hid, gate)
            ).fetchone()
        return bool(row) and hmac_compare(row[0], digest(artifact))


def hmac_compare(a, b):
    import hmac

    return hmac.compare_digest(a, b)
