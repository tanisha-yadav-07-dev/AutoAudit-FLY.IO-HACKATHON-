import tempfile
import time
import unittest

from brain import Brain


class AuthSessionPersistenceTests(unittest.TestCase):
    def test_session_is_persisted_bound_to_subject_and_revocable(self):
        with tempfile.TemporaryDirectory() as directory:
            brain = Brain(directory + "/brain.db")
            sid = "s" * 32
            subject = "google-subject-123"
            brain.create_auth_session(sid, subject, time.time() + 60)
            self.assertTrue(brain.auth_session_active(sid, subject))
            self.assertFalse(brain.auth_session_active(sid, "different-subject"))
            brain.revoke_auth_session(sid)
            self.assertFalse(brain.auth_session_active(sid, subject))
            brain.db.close()

    def test_expired_session_is_not_active(self):
        with tempfile.TemporaryDirectory() as directory:
            brain = Brain(directory + "/brain.db")
            sid = "e" * 32
            brain.create_auth_session(sid, "google-subject-456", time.time() - 1)
            self.assertFalse(brain.auth_session_active(sid, "google-subject-456"))
            brain.db.close()


if __name__ == "__main__":
    unittest.main()
