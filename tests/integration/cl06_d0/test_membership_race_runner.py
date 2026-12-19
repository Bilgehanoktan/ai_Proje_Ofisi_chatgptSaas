"""Synthetic runner guards only; no PG or product acceptance."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import postgres_t02_membership_race as runner


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql):
        if self.conn.broken:
            raise RuntimeError("synthetic failure")
    def fetchone(self):
        return self.conn.row
    def fetchall(self):
        return self.conn.rls


class FakeConnection:
    def __init__(self):
        self.row = ("aicos_d0_test", "cl06_d0_test", "cl06_d0_test", None, "160016", "", "scram-sha-256", False, False, False, False)
        self.rls = [("org_memberships", True, True), ("org_units", True, True)]
        self.autocommit = False
        self.pgconn = SimpleNamespace(used_password=True)
        self.closed = False
        self.rollbacks = 0
        self.broken = False
    def cursor(self):
        return FakeCursor(self)
    def rollback(self):
        self.rollbacks += 1
    def close(self):
        self.closed = True


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.spec = SimpleNamespace(dbname="aicos_d0_test", user="cl06_d0_test")

    def test_valid_guard_leaves_connection_idle(self):
        c = FakeConnection()
        self.assertIs(runner._checked_connect(lambda: c, self.spec), c)
        self.assertEqual(c.rollbacks, 1)
        self.assertFalse(c.closed)

    def test_rejects_wrong_database_role_socket_version_or_privileges(self):
        for index, value in [(0, "prod"), (1, "other"), (2, "other"), (3, "127.0.0.1"), (4, "160015"), (5, "*"), (6, "md5"), (7, True), (8, True), (9, True), (10, True)]:
            with self.subTest(index=index):
                c = FakeConnection()
                row = list(c.row); row[index] = value; c.row = tuple(row)
                with self.assertRaisesRegex(ValueError, "RACE_PG_CONTEXT_HOLD"):
                    runner._checked_connect(lambda: c, self.spec)
                self.assertTrue(c.closed)

    def test_rejects_autocommit_and_passwordless(self):
        for field in ("autocommit", "password"):
            c = FakeConnection()
            if field == "autocommit": c.autocommit = True
            else: c.pgconn.used_password = False
            with self.assertRaisesRegex(ValueError, "RACE_PG_CONTEXT_HOLD"):
                runner._checked_connect(lambda: c, self.spec)
            self.assertTrue(c.closed)

    def test_rejects_missing_and_unforced_rls(self):
        for rls in ([], [("org_memberships", True, False), ("org_units", True, True)], [("org_memberships", True, True)]):
            c = FakeConnection(); c.rls = rls
            with self.assertRaisesRegex(ValueError, "RACE_RLS_HOLD"):
                runner._checked_connect(lambda: c, self.spec)
            self.assertTrue(c.closed)

    def test_query_error_closes_connection(self):
        c = FakeConnection(); c.broken = True
        with self.assertRaises(RuntimeError):
            runner._checked_connect(lambda: c, self.spec)
        self.assertTrue(c.closed)

    def test_git_source_pins_and_dirty_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-C", tmp, *args], stderr=subprocess.DEVNULL, text=True).strip()
            git("init"); git("config", "user.name", "synthetic"); git("config", "user.email", "synthetic@example.invalid")
            r = root / "tests/integration/cl06_d0/postgres_t02_membership_race.py"
            r.parent.mkdir(parents=True); r.write_text("runner\n")
            p = root / "source.py"; p.write_text("source\n")
            git("add", "."); git("commit", "-m", "fixture")
            with patch.object(runner, "_PRODUCT_PINS", {"source.py": runner._blob(p)}):
                receipt = runner._verified_checkout(root)
                self.assertEqual(receipt["commit"], git("rev-parse", "HEAD"))
                r.write_text("dirty\n")
                with self.assertRaisesRegex(ValueError, "RACE_SOURCE_PIN_MISMATCH"):
                    runner._verified_checkout(root)

    def test_preflight_failure_no_password_or_product_import(self):
        args = ["--isolated-dev", "--lock", "x", "--isolation-root", "x", "--socket-dir", "x", "--lock-sha256", "x", "--database", "aicos_d0_test", "--role", "cl06_d0_test", "--tenant", "t", "--company", "c", "--environment", "d", "--unit-id", "u", "--port", "5432"]
        out = io.StringIO()
        with patch.object(runner, "_verified_checkout", side_effect=ValueError("pin")), contextlib.redirect_stdout(out):
            self.assertEqual(runner.main(args), 2)
        self.assertEqual(json.loads(out.getvalue())["status"], "NOT_RUN")


if __name__ == "__main__":
    unittest.main()
