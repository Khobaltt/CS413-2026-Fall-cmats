from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
import unittest

from app import create_app
from auth.passwords import HASHER
from auth.security import ABSOLUTE_SECONDS, IDLE_SECONDS, WINDOW
from database.sqlite import transaction
from support import AUTH, COLLECTIONS, ORIGIN, PROGRAMS, Client, Clock, account

PROGRAM = {"name": "Test", "source": "1"}
COLLECTION = {"name": "Collection"}
CASE = PROGRAM | {"expected": {"kind": "value", "value": "1"}}
WRITES = (
    ("POST", PROGRAMS), ("PUT", PROGRAMS + "/unknown"), ("DELETE", PROGRAMS + "/unknown"),
    ("POST", COLLECTIONS), ("PUT", COLLECTIONS + "/unknown"), ("DELETE", COLLECTIONS + "/unknown"),
    ("POST", COLLECTIONS + "/unknown/cases"),
    ("PUT", COLLECTIONS + "/unknown/cases/other"), ("DELETE", COLLECTIONS + "/unknown/cases/other"),
)
READS = (PROGRAMS, PROGRAMS + "/unknown", COLLECTIONS, COLLECTIONS + "/unknown")


class SecurityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.clock = Clock()
        self.app = create_app(self.path, clock=self.clock)
        self.app.test_client_class = Client
        self.client = self.app.test_client()

    def test_registration_policy_generic_duplicates_and_nfc(self):
        self.client.bootstrap()
        password = "é" * 15 + " unique passphrase "
        body = {"username": "  Student-A ", "password": password}
        for extra in ({"username": "_abc"}, {"username": "ab"}, {"username": "ïabc"},
                      {"password": "a" * 14}):
            self.assertEqual(self.client.post(AUTH + "/register", json=body | extra).status_code, 400)
        self.clock.now += WINDOW
        for rejected in ("x" * 257, "correct horse battery staple", "\ud800" * 16):
            result = self.client.post(AUTH + "/register", json=body | {"password": rejected})
            self.assertEqual(result.status_code, 400)
        created = self.client.post(AUTH + "/register", json=body)
        self.clock.now += WINDOW
        duplicate = self.client.post(AUTH + "/register", json=body | {
            "username": "student-a", "password": token_urlsafe(24)
        })
        self.assertEqual((created.status_code, created.json), (duplicate.status_code, duplicate.json))
        self.assertEqual(created.status_code, 202)
        with transaction(self.path, write=False) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM accounts").fetchone()[0], 1)
        matching = body | {"password": password.replace("é", "e\u0301")}
        self.assertEqual(self.client.login(matching).status_code, 200)
        self.assertEqual(self.client.get(AUTH + "/me").json["username"], "student-a")
        long, cred = account(self.app, "long", password="界" * 256)
        self.assertEqual(long.login(cred).status_code, 200)

    def test_generic_bad_credentials_malformed_verifier_and_upgrade(self):
        _, creds = account(self.app)
        wrong = creds | {"password": token_urlsafe(24)}
        unknown = creds | {"username": "unknown"}
        bad = self.client.login(wrong)
        missing = self.client.login(unknown)
        self.assertEqual((bad.status_code, bad.json), (401, missing.json))
        with transaction(self.path) as connection:
            connection.execute("UPDATE accounts SET verifier=?", ("unreadable",))
        corrupt = self.client.login(creds)
        self.assertEqual(corrupt.json, bad.json)
        from argon2 import PasswordHasher
        old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(creds["password"])
        with transaction(self.path) as connection:
            connection.execute("UPDATE accounts SET verifier=?", (old,))
        self.assertEqual(self.client.login(creds).status_code, 200)
        with transaction(self.path, write=False) as connection:
            actual = connection.execute("SELECT verifier FROM accounts").fetchone()[0]
        self.assertNotEqual(actual, old)
        self.assertFalse(HASHER.check_needs_rehash(actual))
        self.assertTrue(HASHER.verify(actual, creds["password"]))

    def test_cookie_flags_login_logout_and_password_session_rotation(self):
        self.client, creds = account(self.app)
        old = self.client.session_id()
        token = self.client.token
        response = self.client.login(creds)
        self.assertNotEqual(self.client.session_id(), old)
        self.assertNotEqual(self.client.token, token)
        cookie = response.headers.getlist("Set-Cookie")[0]
        for flag in ("HttpOnly", "SameSite=Lax", "Path=/"):
            self.assertIn(flag, cookie)
        for flag in ("Domain=", "Secure"):
            self.assertNotIn(flag, cookie)
        replay = self.app.test_client()
        replay.set_session(old)
        self.assertEqual(replay.get(AUTH + "/me").status_code, 401)
        self.assertEqual(self.client.post(PROGRAMS, json=PROGRAM,
                                        headers={"X-CSRF-Token": token}).status_code, 403)
        other = self.app.test_client()
        self.assertEqual(other.login(creds).status_code, 200)
        old = self.client.session_id()
        old_token = self.client.token
        new = token_urlsafe(32)
        changed = self.client.put(AUTH + "/password", json={
            "current_password": creds["password"], "new_password": new,
        })
        self.assertEqual(changed.status_code, 200)
        self.client.token = changed.json["csrf_token"]
        self.assertNotEqual(self.client.session_id(), old)
        self.assertEqual(other.get(AUTH + "/me").status_code, 401)
        replay.set_session(old)
        self.assertEqual(replay.get(AUTH + "/me").status_code, 401)
        self.assertEqual(self.client.post(PROGRAMS, json=PROGRAM,
                                        headers={"X-CSRF-Token": old_token}).status_code, 403)
        old = self.client.session_id()
        self.assertEqual(self.client.post(AUTH + "/logout").status_code, 204)
        replay.set_session(old)
        self.assertEqual(replay.get(AUTH + "/me").status_code, 401)
        self.assertEqual(replay.login(creds).status_code, 401)
        self.assertEqual(replay.login(creds | {"password": new}).status_code, 200)

    def test_https_cookie_contract(self):
        origin = "https://example.test"
        app = create_app(self.path, origin=origin)
        client = app.test_client()
        creds = {"username": "secureuser", "password": token_urlsafe(24)}
        origin_header = {"Origin": origin}
        response = client.get(AUTH + "/csrf", base_url=origin,
                              headers=origin_header | {"X-CSRF-Bootstrap": "1"})
        hdr = origin_header | {"X-CSRF-Token": response.json["csrf_token"]}
        self.assertEqual(client.post(AUTH + "/register", base_url=origin, headers=hdr, json=creds).status_code, 202)
        login = client.post(AUTH + "/login", base_url=origin, headers=hdr, json=creds)
        self.assertEqual(login.status_code, 200)
        for header in login.headers.getlist("Set-Cookie"):
            self.assertTrue(header.startswith("__Host-"))
            self.assertIn("Secure", header)
            self.assertIn("HttpOnly", header)
            self.assertIn("Path=/", header)
            self.assertNotIn("Domain", header)
        with self.assertRaises(ValueError):
            create_app(self.path, origin="http://example.test")

    def test_session_required_and_idle_absolute_expiry(self):
        for raw in (None, "malformed", token_urlsafe(32)):
            if raw:
                self.client.set_session(raw)
            for method, path in WRITES + tuple(("GET", path) for path in READS):
                result = self.client.open(path, method=method)
                self.assertEqual(result.status_code, 401, (method, path))
                self.assertEqual(result.json["error"]["code"], "authentication_required")
        client, creds = account(self.app)
        self.clock.now = IDLE_SECONDS
        self.assertEqual(client.get(AUTH + "/me").status_code, 401)
        self.assertEqual(client.login(creds).status_code, 200)
        expiry = self.clock.now + ABSOLUTE_SECONDS
        while self.clock.now + 900 < expiry:
            self.clock.now += 900
            self.assertEqual(client.get(PROGRAMS).status_code, 200)
        self.clock.now = expiry
        self.assertEqual(client.get(PROGRAMS).status_code, 401)

    def test_csrf_origin_all_mutations_and_safe_reads(self):
        for path in (AUTH + "/register", AUTH + "/login"):
            self.assertEqual(self.client.post(path).status_code, 403)
        self.assertEqual(self.client.get(AUTH + "/csrf").status_code, 403)
        self.assertEqual(self.client.get(AUTH + "/csrf", headers={
            "Origin": "https://other.test", "X-CSRF-Bootstrap": "1",
        }).status_code, 403)
        self.assertEqual(self.client.get(AUTH + "/csrf", headers={
            "Origin": None, "Sec-Fetch-Site": "same-site", "X-CSRF-Bootstrap": "1",
        }).status_code, 403)
        client, _ = account(self.app)
        for method, path in WRITES + (("POST", AUTH + "/logout"), ("PUT", AUTH + "/password"),
                                      ("POST", AUTH + "/register"), ("POST", AUTH + "/login")):
            for invalid in ({"Origin": "https://other.test"}, {"X-CSRF-Token": ""}, {"X-CSRF-Token": "fake"}):
                result = client.open(path, method=method, headers=invalid)
                self.assertEqual(result.status_code, 403, (method, path, result.json))
        self.assertEqual(client.get(PROGRAMS, headers={"X-CSRF-Token": ""}).status_code, 403)
        client.token = None
        self.assertEqual(client.get(PROGRAMS).json, {"items": [], "next_cursor": None})
        self.assertEqual(client.head(PROGRAMS).status_code, 200)
        self.assertEqual(client.get(COLLECTIONS).json["items"], [])

    def test_ownership_and_cursor_isolation(self):
        alice, _ = account(self.app, "alice")
        bob, _ = account(self.app, "bob")
        program = alice.post(PROGRAMS, json=PROGRAM).json["program"]
        alice.post(PROGRAMS, json=PROGRAM | {"name": "Second"})
        cursor = alice.get(PROGRAMS + "?limit=1").json["next_cursor"]
        self.assertEqual(bob.get(PROGRAMS, query_string={"cursor": cursor}).status_code, 400)
        self.assertEqual(bob.get(PROGRAMS).json["items"], [])
        self.assertEqual(bob.post(PROGRAMS, json=PROGRAM).status_code, 201)
        path = PROGRAMS + "/" + program["id"]
        collection = alice.post(COLLECTIONS, json=COLLECTION).json["collection"]
        parent = COLLECTIONS + "/" + collection["id"]
        case = alice.post(parent + "/cases", json=CASE, headers={"If-Match": '"1"'}).json["collection"]["cases"][0]
        case_path = parent + "/cases/" + case["id"]
        self.assertEqual(bob.get(COLLECTIONS).json["items"], [])
        self.assertEqual(bob.post(COLLECTIONS, json=COLLECTION).status_code, 201)
        for subject, methods in ((path, ("GET", "PUT", "DELETE")),
                                 (parent, ("GET", "PUT", "DELETE")),
                                 (parent + "/cases", ("POST",)), (case_path, ("PUT", "DELETE"))):
            for method in methods:
                result = bob.open(subject, method=method, json={})
                self.assertEqual(result.status_code, 404, (method, subject, result.json))
        for fake in ({"owner": program["id"]}, {"owner_id": program["id"]}):
            self.assertEqual(bob.post(PROGRAMS, json=PROGRAM | fake).status_code, 400)
        self.clock.now = 600
        self.assertEqual(alice.get(PROGRAMS, query_string={"cursor": cursor}).status_code, 400)

    def test_bounded_throttle_and_generic_logs(self):
        _, creds = account(self.app)
        client = self.app.test_client()
        for _ in range(4):
            self.assertEqual(client.login(creds | {"password": token_urlsafe(24)}).status_code, 401)
        self.assertEqual(client.login(creds).status_code, 429)
        # Blocked attempts near the end of the window do not extend it.
        self.clock.now = WINDOW - 1
        self.assertEqual(client.login(creds).status_code, 429)
        self.clock.now = WINDOW
        self.assertEqual(client.login(creds).status_code, 200)
        raw = client.session_id()
        from unittest.mock import patch
        from auth.accounts import Accounts
        with patch.object(Accounts, "get", side_effect=RuntimeError(creds["password"])):
            with self.assertLogs(self.app.logger, level="ERROR") as logs:
                failure = client.get(AUTH + "/me")
        self.assertEqual(failure.status_code, 500)
        me = client.get(AUTH + "/me")
        self.assertEqual(set(me.json), {"id", "username"})
        with transaction(self.path, write=False) as connection:
            verifier = connection.execute("SELECT verifier FROM accounts").fetchone()[0]
        for sensitive in (raw, client.token, verifier, creds["password"]):
            self.assertNotIn(sensitive, me.get_data(as_text=True) + failure.get_data(as_text=True) + str(logs.output))

    def test_password_and_registration_have_separate_rate_limits(self):
        client, creds = account(self.app)
        for _ in range(3):
            self.assertEqual(client.post(AUTH + "/register", json=creds).status_code, 202)
        self.assertEqual(client.post(AUTH + "/register", json=creds).status_code, 429)
        for _ in range(5):
            self.assertEqual(client.put(AUTH + "/password", json={
                "current_password": token_urlsafe(24), "new_password": token_urlsafe(24),
            }).status_code, 401)
        self.assertEqual(client.put(AUTH + "/password", json={
            "current_password": creds["password"], "new_password": token_urlsafe(24),
        }).status_code, 429)
