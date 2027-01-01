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
          CREATE TABLE IF NOT EXISTS auth_sessions(
            sid TEXT PRIMARY KEY,
            sub TEXT NOT NULL,
            expires REAL NOT NULL,
            revoked_at REAL
          );
        """)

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

    def create_auth_session(self, sid, subject, expires):
        if not isinstance(sid, str) or len(sid) < 24:
            raise ValueError("Invalid session id")
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ValueError("Invalid identity subject")
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO auth_sessions(sid,sub,expires,revoked_at) VALUES(?,?,?,NULL) "
                "ON CONFLICT(sid) DO UPDATE SET sub=excluded.sub,expires=excluded.expires,revoked_at=NULL",
                (sid, subject, float(expires)),
            )

    def auth_session_active(self, sid, subject):
        if not isinstance(sid, str) or not isinstance(subject, str):
            return False
        with self.lock:
            row = self.db.execute(
                "SELECT sub,expires,revoked_at FROM auth_sessions WHERE sid=?", (sid,)
            ).fetchone()
        return bool(
            row
            and row[2] is None
            and row[1] > time.time()
            and hmac_compare(row[0], subject)
        )

    def revoke_auth_session(self, sid):
        if not isinstance(sid, str) or len(sid) < 24:
            return
        with self.lock, self.db:
            self.db.execute(
                "UPDATE auth_sessions SET revoked_at=? WHERE sid=? AND revoked_at IS NULL",
                (time.time(), sid),
            )


def hmac_compare(a, b):
    import hmac

    return hmac.compare_digest(a, b)
