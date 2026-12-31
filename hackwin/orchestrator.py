"""Bounded six-agent orchestration and three-hour Discovery scheduler."""

import os
import secrets
import threading
import time
from pathlib import Path

import agents
import sprites_runtime
import vault


DISCOVERY_INTERVAL = 3 * 60 * 60
MAX_REPAIR_ROUNDS = 1


class AgentOrchestrator:
    def __init__(self, brain):
        self.brain = brain
        self.workspace = Path(os.environ.get("WORKSPACE", "workspace"))
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.scheduler = None
        self.threads = {}

    def start(self):
        self.brain.recover_agent_jobs()
        self.scheduler = threading.Thread(
            target=self._schedule_discovery, name="hw-discovery-scheduler", daemon=True
        )
        self.scheduler.start()

    def stop(self):
        self.stop_event.set()

    def _event(self, hid, run_id, agent, state, detail=""):
        self.brain.record_agent_event(hid, run_id, agent, state, detail)

    def _start_job(self, hid, kind, target):
        run_id = secrets.token_hex(16)
        if not self.brain.create_agent_job(run_id, hid, kind, {"agent_order": []}):
            return None
        self._event(hid, run_id, "Orchestrator", "queued", kind + " queued")
        thread = threading.Thread(
            target=target, args=(run_id, hid), name="hw-" + kind[:24], daemon=True
        )
        with self.lock:
            self.threads[run_id] = thread
        thread.start()
        return run_id

    def start_discovery(self):
        if not vault.load_model_key():
            raise RuntimeError("Add your AI API key in Agent Setup first")
        run_id = self._start_job("__system__", "discovery", self._run_discovery)
        if not run_id:
            return self.brain.active_agent_job("__system__", "discovery")
        return run_id

    def start_project(self, hid):
        if not vault.load_model_key():
            raise RuntimeError("Add your AI API key in Agent Setup first")
        if not self.brain.get(hid, "info"):
            raise ValueError("Hackathon project not found")
        if not self.brain.approved(hid, "register", self.brain.approval_artifact(hid, "register")):
            raise PermissionError("Review the official hackathon rules and approve Gate 1 first")
        if not self.brain.approved(hid, "idea", self.brain.approval_artifact(hid, "idea")):
            raise PermissionError("Approve the current concept before the agents build")
        run_id = self._start_job(hid, "project", self._run_project)
        if not run_id:
            return self.brain.active_agent_job(hid, "project")
        return run_id

    def _finish(self, run_id, state, summary):
        self.brain.update_agent_job(run_id, state, {"summary": summary})
        job = self.brain.get_agent_job(run_id)
        if job:
            self._event(job["hid"], run_id, "Orchestrator", state, summary)

    def _run_discovery(self, run_id, hid):
        self.brain.update_agent_job(run_id, "running")
        self._event(hid, run_id, "Discovery", "running", "Searching official hackathon sources and checking eligibility.")
        try:
            new = agents.discover(self.brain)
            result = self.brain.get("_system", "discovery_last_result", {})
            self._event(hid, run_id, "Discovery", "completed",
                        f"Discovery finished. {len(new)} new opportunities; {result.get('updated', 0)} updated. Eligibility still requires owner verification.")
            next_at = time.time() + DISCOVERY_INTERVAL
            self.brain.put("_system", "discovery_next_at", next_at)
            self._finish(run_id, "completed", f"{len(new)} new hackathons found.")
        except Exception:  # noqa: BLE001 - keep the scheduler alive and record a safe failure state
            self.brain.put("_system", "discovery_next_at", time.time() + DISCOVERY_INTERVAL)
            self._event(hid, run_id, "Discovery", "failed", "Search failed. No result was marked as verified; inspect the model key and retry.")
            self._finish(run_id, "failed", "Discovery did not complete.")
        finally:
            with self.lock:
                self.threads.pop(run_id, None)

    def _run_project(self, run_id, hid):
        self.brain.update_agent_job(run_id, "running")
        folder = self.workspace / hid
        try:
            self._event(hid, run_id, "Idea Conceiver", "completed",
                        "Using the approved concept and current hackathon research.")
            self._event(hid, run_id, "Builder", "running", "Generating the approved MVP in the isolated project workspace.")
            agents.build(self.brain, hid, str(folder))
            self._event(hid, run_id, "Builder", "completed",
                        f"Generated {len(agents.read_files(folder))} source files. Code has not been deployed.")
            
            self._event(hid, run_id, "Security & Engineering Quality", "running",
                        "Independent review of source, secret handling, injection risks, dependencies, and agent boundaries.")
            findings = agents.security_review(self.brain, hid, str(folder))
            actionable = [f for f in findings if isinstance(f, dict) and f.get("severity") in ("critical", "high", "medium")]
            if actionable:
                changed = agents.apply_security_fixes(self.brain, hid, str(folder), actionable)
                self._event(hid, run_id, "Builder", "completed",
                            f"Applied a bounded remediation pass to {len(changed)} file(s).")
                findings = agents.security_review(self.brain, hid, str(folder))
            unresolved = [f for f in findings if isinstance(f, dict) and f.get("severity") in ("critical", "high", "medium")]
            if unresolved:
                self._event(hid, run_id, "Security & Engineering Quality", "blocked",
                            f"{len(unresolved)} medium-or-higher findings remain. Release is blocked; inspect the findings before continuing.")
                self._finish(run_id, "blocked", "Security findings require human review.")
                return
            self._event(hid, run_id, "Security & Engineering Quality", "completed",
                        "No unresolved medium-or-higher model-review findings. This is not a security certification.")
            
            self._event(hid, run_id, "UI & Tests", "running",
                        "Preparing the browser test matrix for mobile, tablet, and desktop.")
            agents.ui_review(self.brain, hid, str(folder))
            report = self._run_playwright(hid, folder)
            for attempt in range(MAX_REPAIR_ROUNDS + 1):
                self.brain.put(hid, "qa", {**report, "code_digest": agents.digest(agents.read_files(folder))})
                if not report.get("fails"):
                    break
                if attempt >= MAX_REPAIR_ROUNDS:
                    self._event(hid, run_id, "UI & Tests", "failed",
                                f"Playwright reported {len(report.get('fails', []))} failure(s). Packaging is blocked.")
                    self._finish(run_id, "failed", "Responsive browser tests did not pass.")
                    return
                self._event(hid, run_id, "Builder", "running",
                            "Repairing reproducible browser failures once; the test scope remains unchanged.")
                agents.repair_from_qa(self.brain, hid, str(folder), report)
                self._event(hid, run_id, "Builder", "completed", "One bounded UI/test repair pass finished.")
                findings = agents.security_review(self.brain, hid, str(folder))
                unresolved = [f for f in findings if isinstance(f, dict) and f.get("severity") in ("critical", "high", "medium")]
                if unresolved:
                    self._event(hid, run_id, "Security & Engineering Quality", "blocked",
                                "Security review found unresolved findings after UI repair.")
                    self._finish(run_id, "blocked", "Security retest blocked the pipeline.")
                    return
                report = self._run_playwright(hid, folder)
            self._event(hid, run_id, "UI & Tests", "completed",
                        "Playwright passed the configured mobile, tablet, and desktop checks. Screenshots are attached to the evidence archive.")
            
            self._event(hid, run_id, "Submission & Delivery", "running",
                        "Preparing submission materials from the verified source and test evidence.")
            agents.package(self.brain, hid, str(folder))
            self._event(hid, run_id, "Submission & Delivery", "completed",
                        "Submission package prepared. External registration and final submission remain manual.")
            self._finish(run_id, "completed", "All six agent stages completed; review the artifacts before submission.")
        except PermissionError as exc:
            self._event(hid, run_id, "Orchestrator", "blocked", str(exc))
            self._finish(run_id, "blocked", str(exc))
        except (sprites_runtime.SpritesError, sprites_runtime.SpritesNotConfigured):
            self._event(hid, run_id, "UI & Tests", "blocked",
                        "Private Playwright Tester is not configured or did not complete. No QA pass was recorded.")
            self._finish(run_id, "blocked", "Playwright infrastructure is not ready.")
        except Exception:  # noqa: BLE001 - suppress secret-bearing provider and tool exceptions
            self._event(hid, run_id, "Orchestrator", "failed",
                        "An agent failed. Sensitive exception details were suppressed; inspect server diagnostics.")
            self._finish(run_id, "failed", "Agent pipeline failed; no final delivery approval was created.")
        finally:
            with self.lock:
                self.threads.pop(run_id, None)

    def _run_playwright(self, hid, folder):
        required = (
            os.environ.get("SPRITES_TESTER_TEMPLATE"),
            os.environ.get("SPRITES_TESTER_CHECKPOINT"),
            os.environ.get("SPRITES_BUILDER_SPRITE"),
        )
        if not all(required):
            raise sprites_runtime.SpritesNotConfigured("Remote Playwright Tester configuration is missing")
        return sprites_runtime.run_remote_qa(
            agents.read_files(folder),
            required[0],
            required[1],
            str(folder / "evidence"),
        )

    def _schedule_discovery(self):
        while not self.stop_event.wait(30):
            try:
                if not vault.load_model_key():
                    continue
                next_at = self.brain.get("_system", "discovery_next_at", 0)
                if time.time() >= float(next_at or 0) and not self.brain.active_agent_job("__system__", "discovery"):
                    self.start_discovery()
            except Exception:  # noqa: BLE001,S112 - scheduler retries on the next bounded tick
                # Scheduler errors are retried on the next tick; never crash the web server.
                continue
