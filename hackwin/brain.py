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
          CREATE TABLE IF NOT EXISTS agent_jobs(
            run_id TEXT PRIMARY KEY, hid TEXT NOT NULL, kind TEXT NOT NULL,
            state TEXT NOT NULL, payload TEXT NOT NULL, started_at REAL NOT NULL, updated_at REAL NOT NULL
          );
          CREATE INDEX IF NOT EXISTS agent_jobs_state_idx ON agent_jobs(state, updated_at);
          CREATE TABLE IF NOT EXISTS agent_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, hid TEXT NOT NULL, run_id TEXT NOT NULL,
            agent TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL
          );
          CREATE INDEX IF NOT EXISTS agent_events_project_idx ON agent_events(hid, id);
        """)

    def create_agent_job(self, run_id, hid, kind, payload=None):
        now = time.time()
        with self.lock, self.db:
            active = self.db.execute(
                "SELECT run_id FROM agent_jobs WHERE hid=? AND state IN ('queued','running') LIMIT 1",
                (hid,),
            ).fetchone()
            if active:
                return False
            self.db.execute(
                "INSERT INTO agent_jobs VALUES(?,?,?,?,?,?,?)",
                (run_id, hid, kind, "queued", json.dumps(payload or {}, ensure_ascii=False), now, now),
            )
            return True

    def update_agent_job(self, run_id, state, payload=None):
        if state not in ("queued", "running", "completed", "failed", "blocked", "cancelled", "interrupted"):
            raise ValueError("Invalid agent job state")
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT payload FROM agent_jobs WHERE run_id=?", (run_id,)
            ).fetchone()
            if not row:
                return False
            current = json.loads(row[0])
            if payload:
                current.update(payload)
            self.db.execute(
                "UPDATE agent_jobs SET state=?, payload=?, updated_at=? WHERE run_id=?",
                (state, json.dumps(current, ensure_ascii=False), time.time(), run_id),
            )
            return True

    def get_agent_job(self, run_id):
        with self.lock:
            row = self.db.execute(
                "SELECT run_id,hid,kind,state,payload,started_at,updated_at FROM agent_jobs WHERE run_id=?",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return {"run_id": row[0], "hid": row[1], "kind": row[2], "state": row[3],
                "payload": json.loads(row[4]), "started_at": row[5], "updated_at": row[6]}

    def active_agent_job(self, hid, kind=None):
        query = "SELECT run_id FROM agent_jobs WHERE hid=? AND state IN ('queued','running')"
        args = [hid]
        if kind:
            query += " AND kind=?"
            args.append(kind)
        query += " ORDER BY started_at DESC LIMIT 1"
        with self.lock:
            row = self.db.execute(query, tuple(args)).fetchone()
        return row[0] if row else None

    def record_agent_event(self, hid, run_id, agent, state, detail=""):
        if state not in ("queued", "running", "completed", "failed", "blocked", "skipped"):
            raise ValueError("Invalid agent event state")
        detail = str(detail)[:1600]
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO agent_events(hid,run_id,agent,state,detail,created_at) VALUES(?,?,?,?,?,?)",
                (hid, run_id, agent[:80], state, detail, time.time()),
            )

    def agent_events(self, hid, limit=60):
        with self.lock:
            rows = self.db.execute(
                "SELECT run_id,agent,state,detail,created_at FROM agent_events WHERE hid=? ORDER BY id DESC LIMIT ?",
                (hid, max(1, min(int(limit), 100))),
            ).fetchall()
        return [{"run_id": r[0], "agent": r[1], "state": r[2], "detail": r[3], "at": r[4]} for r in reversed(rows)]

    def recover_agent_jobs(self):
        with self.lock, self.db:
            rows = self.db.execute(
                "SELECT run_id,hid,kind FROM agent_jobs WHERE state IN ('queued','running')"
            ).fetchall()
            self.db.execute(
                "UPDATE agent_jobs SET state='interrupted',updated_at=? WHERE state IN ('queued','running')",
                (time.time(),),
            )
            for run_id, hid, kind in rows:
                self.db.execute(
                    "INSERT INTO agent_events(hid,run_id,agent,state,detail,created_at) VALUES(?,?,?,?,?,?)",
                    (hid, run_id, "Orchestrator", "failed", "Previous process stopped before the job completed.", time.time()),
                )
        return len(rows)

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
