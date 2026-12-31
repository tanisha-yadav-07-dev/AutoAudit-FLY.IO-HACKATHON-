import re
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from public import Handler, LimitedServer


class PublicLandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LimitedServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_home_is_public_and_contains_cookie_controls(self):
        # B310 is safe here: the target is a fixed loopback-only test server.
        with urlopen(self.base + "/", timeout=3) as response:  # nosec B310
            page = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn('id="cookieNotice"', page)
            self.assertIn('id="cookieAccept"', page)
            self.assertIn('id="cookieReject"', page)
            self.assertIn('id="cookiePolicy"', page)
            self.assertNotIn("Workspace setup required", page)
            self.assertNotIn("Admin password", page)
            self.assertNotIn("Turnstile", page)
            self.assertNotIn("Set-Cookie", str(response.headers))

    def test_cookie_preference_is_not_a_session_or_auth_cookie(self):
        with urlopen(self.base + "/", timeout=3) as response:  # nosec B310
            page = response.read().decode("utf-8")
            self.assertIn("localStorage.setItem(consentKey,choice)", page)
            self.assertNotIn("sessionStorage", page)
            self.assertNotIn("document.cookie", page)
            self.assertNotIn("Set-Cookie", str(response.headers))

    def test_security_headers_use_nonce_without_unsafe_inline(self):
        with urlopen(self.base + "/", timeout=3) as response:  # nosec B310
            csp = response.headers.get("Content-Security-Policy", "")
            page = response.read().decode("utf-8")
            match = re.search(r"script-src 'nonce-([^']+)'", csp)
            self.assertIsNotNone(match)
            self.assertIn('nonce="' + match.group(1) + '"', page)
            self.assertNotIn("unsafe-inline", csp)
            self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")

    def test_unknown_routes_are_not_exposed(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/admin", timeout=3)  # nosec B310
        self.assertEqual(error.exception.code, 404)

    def test_mutating_requests_are_not_exposed(self):
        request = Request(self.base + "/", data=b"{}", method="POST")
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)  # nosec B310
        self.assertEqual(error.exception.code, 405)
        self.assertEqual(error.exception.headers.get("Allow"), "GET, HEAD")

    def test_health_endpoint(self):
        with urlopen(self.base + "/healthz", timeout=3) as response:  # nosec B310
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b'{"status":"ok"}')


if __name__ == "__main__":
    unittest.main()
