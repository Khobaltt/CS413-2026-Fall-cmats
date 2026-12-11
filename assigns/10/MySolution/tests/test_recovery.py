import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from app import create_app
from recovery import backup, check, restore
from support import AUTH, COLLECTIONS, PROGRAMS, Client, account

ROOT = Path(__file__).resolve().parents[1]


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "live.sqlite3"

    def app(self, path=None):
        app = create_app(path or self.path)
        app.test_client_class = Client
        return app

    def test_restart_and_validated_backup_restore(self):
        client, credentials = account(self.app())
        initial = client.post(PROGRAMS, json={"name": "One", "source": "1"}).json["program"]
        raw = client.session_id()
        archive = self.root / "backup.sqlite3"
        backup(self.path, archive)
        self.assertNotIn(raw.encode(), archive.read_bytes())
        client.post(PROGRAMS, json={"name": "Two", "source": "2"})
        restarted = self.app().test_client()
        restarted.set_session(raw)
        self.assertEqual(restarted.get(AUTH + "/me").status_code, 401)
        self.assertEqual(restarted.login(credentials).status_code, 200)
        self.assertEqual(len(restarted.get(PROGRAMS).json["items"]), 2)
        restored = self.root / "restored.sqlite3"
        restore(archive, restored)
        check(restored)
        reopened = self.app(restored).test_client()
        self.assertEqual(reopened.login(credentials).status_code, 200)
        self.assertEqual(reopened.get(PROGRAMS).json["items"], [initial])
        invalid = self.root / "invalid.sqlite3"
        invalid.write_text("invalid sqlite")
        from sqlite3 import DatabaseError
        with self.assertRaises((ValueError, DatabaseError)):
            restore(invalid, self.path)
        self.assertEqual(len(restarted.get(PROGRAMS).json["items"]), 2)
        # Exercise replacement of an existing database after the application stops.
        restore(archive, self.path)
        check(self.path)
        self.assertEqual(restarted.get(PROGRAMS).json["items"], [initial])

    def test_process_crash_before_and_after_commit(self):
        client, credentials = account(self.app())
        created = client.post(COLLECTIONS, json={"name": "Atomic"}).json["collection"]
        parent = COLLECTIONS + "/" + created["id"]
        for side, code, revision in (("before", 70, 1), ("after", 71, 2)):
            env = os.environ | {"PYTHONPATH": str(ROOT)}
            result = subprocess.run([sys.executable, "tests/crash_worker.py", str(self.path),
                                     parent + "/cases", side],
                                    cwd=ROOT, env=env, input=credentials["password"],
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stderr)
            check(self.path)
            rebooted = self.app().test_client()
            self.assertEqual(rebooted.login(credentials).status_code, 200)
            record = rebooted.get(parent).json["collection"]
            self.assertEqual(record["revision"], revision)
            if side == "before":
                self.assertEqual(record, created)
            else:
                self.assertEqual(len(record["cases"]), 1)
                case = record["cases"][0]
                self.assertEqual((case["name"], case["source"], case["expected"]),
                                 ("Injected", "42", {"kind": "value", "value": "42"}))
