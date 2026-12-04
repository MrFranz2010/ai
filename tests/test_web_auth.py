import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
import web_auth

WEB = Path(app.__file__).resolve().parent / "web"


class PasswordTests(unittest.TestCase):
    def test_hash_is_salted_and_verifiable(self):
        first = web_auth.hash_password("password-lunga")
        second = web_auth.hash_password("password-lunga")
        self.assertNotEqual(first, second)
        self.assertTrue(web_auth.verify_password("password-lunga", first))
        self.assertFalse(web_auth.verify_password("password-sbagliata", first))

    def test_short_passwords_are_rejected(self):
        with self.assertRaises(web_auth.PasswordError):
            web_auth.hash_password("corta")

    def test_sessions_expire_and_detect_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = web_auth.AuthGate(
                state_file=Path(directory) / "auth.json", username="nokk"
            )
            gate.set_password("password-lunga")
            token = gate.issue_session(now=1_000_000)
            self.assertTrue(gate.session_valid(token, now=1_000_100))
            self.assertFalse(
                gate.session_valid(token, now=1_000_000 + web_auth.SESSION_TTL + 1)
            )
            expiry, _, signature = token.partition(".")
            tampered = ("1" if signature.startswith("0") else "0") + signature[1:]
            self.assertFalse(gate.session_valid(f"{expiry}.{tampered}", now=1_000_100))

    def test_changing_the_password_invalidates_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = web_auth.AuthGate(
                state_file=Path(directory) / "auth.json", username="nokk"
            )
            gate.set_password("password-lunga")
            old_token = gate.issue_session()
            gate.set_password("password-nuova")
            self.assertFalse(gate.session_valid(old_token))

    def test_attempt_limit_blocks_then_recovers(self):
        gate = web_auth.AuthGate(state_file=None, username="nokk")
        for _ in range(web_auth.MAX_FAILURES):
            self.assertTrue(gate.allow("1.2.3.4"))
            gate.fail("1.2.3.4")
        self.assertFalse(gate.allow("1.2.3.4"))
        gate.reset("1.2.3.4")
        self.assertTrue(gate.allow("1.2.3.4"))

    def test_env_password_cannot_be_changed_from_the_page(self):
        gate = web_auth.AuthGate(state_file=None, username="nokk", env_password="x" * 20)
        self.assertTrue(gate.enabled)
        self.assertFalse(gate.editable)
        self.assertTrue(gate.verify("nokk", "x" * 20))
        with self.assertRaises(web_auth.PasswordError):
            gate.set_password("password-lunga")


class PlatformTests(unittest.TestCase):
    def test_platforms_are_described_from_the_user_agent(self):
        cases = {
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36": "Windows · Chrome",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "Version/17.0 Mobile/15E148 Safari/604.1": "iPhone · Safari",
            "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0":
                "Linux · Firefox",
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120.0 Mobile":
                "Android · Chrome",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_5) AppleWebKit/605.1 "
            "Version/17.0 Safari/605.1": "macOS · Safari",
            "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0 Safari/537.36 Edg/120.0":
                "Windows · Edge",
            "curl/8.4.0": "Script o strumento",
            "": web_auth.UNKNOWN_PLATFORM,
        }
        for agent, expected in cases.items():
            self.assertEqual(web_auth.describe_platform(agent), expected, agent)


class LoginGateTests(unittest.TestCase):
    PASSWORD = "password-di-prova"

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.old_config = app.CONFIG_FILE
        app.CONFIG_FILE = cls.root / "config.json"
        cls.gate = web_auth.AuthGate(
            state_file=lambda: cls.root / "nokk-auth.json", username="nokk"
        )
        cls.gate.set_password(cls.PASSWORD)
        cls.old_auth = app.AUTH
        app.AUTH = cls.gate
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        app.AUTH = cls.old_auth
        app.CONFIG_FILE = cls.old_config
        cls.directory.cleanup()

    def setUp(self):
        self.gate.reset("127.0.0.1")

    def request(self, method, path, body=None, cookie="", extra_headers=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=10
        )
        headers = dict(extra_headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response, raw

    def login(self):
        response, raw = self.request(
            "POST", "/api/login", {"username": "nokk", "password": self.PASSWORD}
        )
        self.assertEqual(response.status, 200, raw)
        cookie = response.getheader("Set-Cookie") or ""
        return cookie.split(";", 1)[0]

    def test_pages_redirect_to_the_login_page(self):
        response, _ = self.request("GET", "/")
        self.assertEqual(response.status, 303)
        self.assertEqual(response.getheader("Location"), "/login")
        response, _ = self.request("GET", "/?x=1")
        self.assertIn("/login?next=", response.getheader("Location") or "")

    def test_the_login_page_is_public(self):
        response, raw = self.request("GET", "/login")
        self.assertEqual(response.status, 200)
        self.assertIn(b"login-form", raw)
        for asset in ("/login.css", "/login.js", "/favicon.svg"):
            response, _ = self.request("GET", asset)
            self.assertEqual(response.status, 200, asset)

    def test_api_requires_a_session(self):
        response, raw = self.request("GET", "/api/config")
        self.assertEqual(response.status, 401)
        self.assertIn("login", json.loads(raw))

    def test_login_sets_a_cookie_that_opens_the_app(self):
        cookie = self.login()
        response, _ = self.request("GET", "/", cookie=cookie)
        self.assertEqual(response.status, 200)
        response, raw = self.request("GET", "/api/session", cookie=cookie)
        self.assertEqual(response.status, 200)
        self.assertTrue(json.loads(raw)["authenticated"])
        response, _ = self.request("POST", "/api/logout", {}, cookie=cookie)
        self.assertEqual(response.status, 200)
        self.assertIn("Max-Age=0", response.getheader("Set-Cookie") or "")

    def test_logout_everywhere_closes_every_session(self):
        first = self.login()
        second = self.login()
        response, raw = self.request("POST", "/api/logout", {"all": True}, cookie=first)
        self.assertEqual(response.status, 200)
        payload = json.loads(raw)
        self.assertTrue(payload["all"])
        self.assertIn("tutti", payload["message"])
        self.assertEqual(self.request("GET", "/", cookie=first)[0].status, 303)
        self.assertEqual(self.request("GET", "/", cookie=second)[0].status, 303)
        self.assertEqual(self.request("GET", "/", cookie=self.login())[0].status, 200)

    def test_the_login_history_keeps_the_last_fifteen_addresses(self):
        browser = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        )
        for index in range(17):
            response, raw = self.request(
                "POST",
                "/api/login",
                {"username": "nokk", "password": self.PASSWORD},
                extra_headers={
                    "User-Agent": browser,
                    "X-Forwarded-For": f"198.51.100.{index}",
                },
            )
            self.assertEqual(response.status, 200, raw)
        cookie = self.login()
        response, raw = self.request("GET", "/api/session", cookie=cookie)
        self.assertEqual(response.status, 200)
        logins = json.loads(raw)["logins"]
        self.assertEqual(len(logins), web_auth.LOGIN_HISTORY_LIMIT)
        self.assertEqual(logins[0]["ip"], "127.0.0.1")
        self.assertEqual(logins[1]["ip"], "198.51.100.16")
        self.assertEqual(logins[1]["platform"], "Windows · Chrome")
        self.assertIsInstance(logins[1]["at"], int)

    def test_the_login_history_prefers_the_cloudflare_address(self):
        browser = (
            "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) "
            "Gecko/20100101 Firefox/121.0"
        )
        response, raw = self.request(
            "POST",
            "/api/login",
            {"username": "nokk", "password": self.PASSWORD},
            extra_headers={
                "User-Agent": browser,
                "CF-Connecting-IP": "203.0.113.7",
                "X-Forwarded-For": "10.0.0.1, 198.51.100.9",
            },
        )
        self.assertEqual(response.status, 200, raw)
        cookie = self.login()
        response, raw = self.request("GET", "/api/session", cookie=cookie)
        self.assertEqual(response.status, 200)
        logins = json.loads(raw)["logins"]
        self.assertEqual(logins[0]["ip"], "127.0.0.1")
        self.assertEqual(logins[1]["ip"], "203.0.113.7")
        self.assertEqual(logins[1]["platform"], "Linux · Firefox")

    def test_wrong_password_is_rejected_and_limited(self):
        response, _ = self.request(
            "POST", "/api/login", {"username": "nokk", "password": "sbagliata"}
        )
        self.assertEqual(response.status, 401)
        for _ in range(web_auth.MAX_FAILURES):
            self.request(
                "POST", "/api/login", {"username": "nokk", "password": "sbagliata"}
            )
        response, raw = self.request(
            "POST", "/api/login", {"username": "nokk", "password": self.PASSWORD}
        )
        self.assertEqual(response.status, 429)
        self.assertIn("Troppi", json.loads(raw)["error"])

    def test_password_change_requires_the_current_session(self):
        response, _ = self.request(
            "POST", "/api/password", {"action": "set", "password": "password-nuova"}
        )
        self.assertEqual(response.status, 401)

    def test_password_change_refreshes_the_session(self):
        cookie = self.login()
        response, _ = self.request(
            "POST",
            "/api/password",
            {"action": "set", "password": "password-nuova"},
            cookie=cookie,
        )
        self.assertEqual(response.status, 200)
        new_cookie = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        self.assertEqual(self.request("GET", "/", cookie=cookie)[0].status, 303)
        self.assertEqual(self.request("GET", "/", cookie=new_cookie)[0].status, 200)
        self.gate.set_password(self.PASSWORD)


class FirstRunSetupTests(unittest.TestCase):
    """Senza password, chi arriva da Internet crea la password al primo accesso."""

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.old_config = app.CONFIG_FILE
        app.CONFIG_FILE = cls.root / "config.json"
        cls.gate = web_auth.AuthGate(
            state_file=lambda: cls.root / "nokk-auth.json", username="nokk"
        )
        cls.old_auth = app.AUTH
        app.AUTH = cls.gate
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        app.AUTH = cls.old_auth
        app.CONFIG_FILE = cls.old_config
        cls.directory.cleanup()

    def request(self, method, path, body=None, cookie="", forwarded=False):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=10
        )
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        if forwarded:
            headers["X-Forwarded-For"] = "203.0.113.5"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response, raw

    def test_a_public_visitor_is_sent_to_the_setup_form(self):
        response, _ = self.request("GET", "/", forwarded=True)
        self.assertEqual(response.status, 303)
        self.assertEqual(response.getheader("Location"), "/login?setup=1")
        response, raw = self.request("GET", "/api/config", forwarded=True)
        self.assertEqual(response.status, 401)
        self.assertIn("setup", json.loads(raw))

    def test_local_access_stays_open_before_setup(self):
        response, _ = self.request("GET", "/")
        self.assertEqual(response.status, 200)

    def test_setup_sets_the_password_and_opens_a_session(self):
        response, raw = self.request(
            "POST", "/api/setup", {"password": "corta"}, forwarded=True
        )
        self.assertEqual(response.status, 400, raw)
        response, raw = self.request(
            "POST", "/api/setup", {"password": "prima-password"}, forwarded=True
        )
        self.assertEqual(response.status, 200, raw)
        cookie = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        self.assertTrue(self.gate.enabled)
        response, _ = self.request("GET", "/", cookie=cookie, forwarded=True)
        self.assertEqual(response.status, 200)
        response, _ = self.request("GET", "/", forwarded=True)
        self.assertEqual(response.status, 303)
        response, raw = self.request(
            "POST", "/api/setup", {"password": "seconda-password"}, forwarded=True
        )
        self.assertEqual(response.status, 409)

    def test_setup_is_disabled_when_the_password_comes_from_the_environment(self):
        gate = web_auth.AuthGate(
            state_file=None, username="nokk", env_password="x" * 20
        )
        self.assertFalse(gate.editable)
        with self.assertRaises(web_auth.PasswordError):
            gate.set_password("prima-password")


class SecurityUiWiringTests(unittest.TestCase):
    def test_the_security_panel_and_login_page_exist(self):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        for marker in (
            'id="settings-tab-security"', 'id="settings-panel-security"',
            'id="security-password"', 'id="security-save"',
            'id="security-logout"', 'id="security-logout-all"',
            'id="security-logins"', "Esci da tutti i dispositivi", "Sicurezza",
        ):
            self.assertIn(marker, page)
        script = (WEB / "app.js").read_text(encoding="utf-8")
        for marker in (
            "loadSecuritySettings", "/api/password", "/api/logout",
            "renderLoginHistory", "securityLogoutAll",
        ):
            self.assertIn(marker, script)
        login = (WEB / "login.html").read_text(encoding="utf-8")
        self.assertIn('id="login-form"', login)
        self.assertIn('href="/login.css"', login)
        self.assertIn('src="/login.js"', login)
        self.assertIn('id="login-password-confirm"', login)
        login_script = (WEB / "login.js").read_text(encoding="utf-8")
        for marker in ("/api/setup", "renderSetup", "setup_required"):
            self.assertIn(marker, login_script)


if __name__ == "__main__":
    unittest.main()
