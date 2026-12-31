"""Tests for the three-hour discovery scheduler."""
import os
import time
import unittest
from unittest.mock import patch

from brain import Brain
from scheduler import DEFAULT_INTERVAL, DiscoveryScheduler


class DiscoverySchedulerTests(unittest.TestCase):
    def test_default_schedule_is_three_hours_and_persisted(self):
        brain = Brain(":memory:")
        scheduler = DiscoveryScheduler(brain)
        self.assertEqual(scheduler.interval, DEFAULT_INTERVAL)
        next_at = brain.get("_system", "discovery_next_at")
        self.assertGreater(next_at, time.time())
        self.assertLessEqual(next_at - time.time(), DEFAULT_INTERVAL + 1)
        self.assertEqual(scheduler.status()["state"], "scheduled")

    def test_manual_run_uses_connected_provider_and_reschedules(self):
        brain = Brain(":memory:")
        scheduler = DiscoveryScheduler(brain, interval_seconds=10800)
        with (
            patch.dict(os.environ, {"LLM": "openai"}),
            patch("scheduler.vault.load", return_value={"openai": {"key": "x"}}),
            patch("scheduler.agents.discover", return_value=["a1b2c3d4"]) as discover,
        ):
            result = scheduler.run_now()
        self.assertEqual(result, ["a1b2c3d4"])
        discover.assert_called_once_with(brain)
        status = scheduler.status()
        self.assertEqual(status["state"], "scheduled")
        self.assertEqual(status["last_new_count"], 1)
        self.assertGreater(status["next_run_at"], status["last_completed_at"])

    def test_missing_provider_fails_closed_without_calling_agent(self):
        brain = Brain(":memory:")
        scheduler = DiscoveryScheduler(brain)
        with (
            patch("scheduler.vault.load", return_value={}),
            patch("scheduler.agents.discover") as discover,
            self.assertRaises(RuntimeError),
        ):
            scheduler.run_now()
        discover.assert_not_called()
        self.assertEqual(scheduler.status()["state"], "waiting_for_provider")

    def test_concurrent_manual_run_is_rejected(self):
        brain = Brain(":memory:")
        scheduler = DiscoveryScheduler(brain)
        self.assertTrue(scheduler.lock.acquire(blocking=False))
        try:
            with self.assertRaises(RuntimeError):
                scheduler.run_now()
        finally:
            scheduler.lock.release()

    def test_interval_is_bounded(self):
        brain = Brain(":memory:")
        self.assertEqual(DiscoveryScheduler(brain, interval_seconds=1).interval, 900)
        self.assertEqual(DiscoveryScheduler(brain, interval_seconds=999999).interval, 86400)


if __name__ == "__main__":
    unittest.main()
