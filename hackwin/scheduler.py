"""Single-instance 3-hour hackathon discovery scheduler.

Runs only with a configured user-owned LLM provider. It never registers or
submits; it only adds validated discovery candidates to the shared brain.
"""
import os
import sqlite3
import threading
import time

import vault


DEFAULT_INTERVAL = 3 * 60 * 60


class DiscoveryScheduler:
    def __init__(self, brain, interval_seconds=None):
        configured = interval_seconds
        if configured is None:
            try:
                configured = int(os.environ.get("HW_DISCOVERY_INTERVAL_SECONDS", DEFAULT_INTERVAL))
            except ValueError:
                configured = DEFAULT_INTERVAL
        self.interval = max(900, min(86400, configured))
        self.brain = brain
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        if self.brain.get("_system", "discovery_next_at") is None:
            self.brain.put("_system", "discovery_next_at", time.time() + self.interval)
            self.brain.put("_system", "discovery_status", {
                "state": "scheduled",
                "interval_seconds": self.interval,
                "next_run_at": time.time() + self.interval,
            })

    def status(self):
        status = self.brain.get("_system", "discovery_status", {}) or {}
        status["interval_seconds"] = self.interval
        status["next_run_at"] = self.brain.get("_system", "discovery_next_at")
        return status

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(
            target=self._loop, name="hackwin-discovery", daemon=True
        )
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)

    def run_now(self):
        """Manual trigger; refuses overlapping work and reports a safe error."""
        if not self.lock.acquire(blocking=False):
            raise RuntimeError("Discovery is already running")
        try:
            return self._perform(manual=True)
        finally:
            self.lock.release()

    def _provider_ready(self):
        connected = vault.load()
        selected = os.environ.get("LLM") or next(
            (name for name in ("anthropic", "openai", "gemini") if name in connected), None
        )
        return selected in ("anthropic", "openai") and selected in connected

    def _perform(self, manual):
        now = time.time()
        self.brain.put("_system", "discovery_status", {
            "state": "running",
            "interval_seconds": self.interval,
            "last_started_at": now,
            "next_run_at": now + self.interval,
        })
        try:
            if not self._provider_ready():
                raise RuntimeError("No connected LLM provider")
            import agents

            new_ids = agents.discover(self.brain)
            completed = time.time()
            status = {
                "state": "scheduled",
                "interval_seconds": self.interval,
                "last_started_at": now,
                "last_completed_at": completed,
                "last_new_count": len(new_ids),
                "next_run_at": completed + self.interval,
            }
            self.brain.put("_system", "discovery_status", status)
            self.brain.put("_system", "discovery_next_at", completed + self.interval)
            return new_ids
        except (KeyError, OSError, RuntimeError, SystemExit, TypeError, ValueError, sqlite3.Error) as exc:
            completed = time.time()
            status = {
                "state": "waiting_for_provider" if isinstance(exc, RuntimeError) and str(exc) == "No connected LLM provider" else "error",
                "interval_seconds": self.interval,
                "last_started_at": now,
                "last_completed_at": completed,
                "last_error_code": type(exc).__name__,
                "next_run_at": completed + self.interval,
            }
            self.brain.put("_system", "discovery_status", status)
            self.brain.put("_system", "discovery_next_at", completed + self.interval)
            if manual:
                raise RuntimeError(
                    "Discovery could not complete. Check the connected provider and model configuration."
                ) from None
            return []

    def _loop(self):
        while not self.stop_event.is_set():
            next_at = self.brain.get("_system", "discovery_next_at")
            if not isinstance(next_at, (int, float)):
                next_at = time.time() + self.interval
                self.brain.put("_system", "discovery_next_at", next_at)
            delay = max(1, min(60, next_at - time.time()))
            if self.stop_event.wait(delay):
                return
            if time.time() >= next_at and self.lock.acquire(blocking=False):
                try:
                    self._perform(manual=False)
                finally:
                    self.lock.release()
