"""Unit tests verifying CL-06 psycopg connection factory against postgres_session.postgres_transaction."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "product" / "ai-company-os-backend"))

from app.core.transaction.postgres_session import (
    CommitOutcomeUnknown,
    postgres_transaction,
    protected_postgres_transaction,
)
from psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    PINNED_LIBPQ_VERSION,
    PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)


class _FakeCursor:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def execute(self, sql: str) -> None:
        self.log.append(f"exec:{sql}")


class _FakeConn:
    def __init__(self, *, autocommit: bool = False, fail_commit: bool = False) -> None:
        self.autocommit = autocommit
        self.fail_commit = fail_commit
        self.log: list[str] = []

    @contextmanager
    def cursor(self):
        self.log.append("cursor_enter")
        yield _FakeCursor(self.log)
        self.log.append("cursor_exit")

    def commit(self) -> None:
        self.log.append("commit")
        if self.fail_commit:
            raise RuntimeError("boom")

    def rollback(self) -> None:
        self.log.append("rollback")

    def close(self) -> None:
        self.log.append("close")


class CL06PsycopgFactoryTests(unittest.TestCase):
    def _spec(self) -> CL06SocketConnectionSpec:
        return CL06SocketConnectionSpec(
            socket_dir=Path("/var/tmp/aios_pg16_sock") if Path("/").is_absolute() else Path(r"C:\AIOS\sock"),
            port=55439,
            dbname="postgres",
            user="postgres",
        )

    def test_valid_spec_and_postgres_transaction_commit_and_close(self) -> None:
        seen_kwargs: list[dict] = []
        conns: list[_FakeConn] = []

        def fake_driver(**kwargs):
            seen_kwargs.append(kwargs)
            c = _FakeConn(autocommit=False)
            conns.append(c)
            return c

        connect = build_cl06_psycopg_connect_factory(
            self._spec(),
            password_provider=lambda: "scram-fixture-secret",
            driver_connect=fake_driver,
        )
        with postgres_transaction(connect, mapping=object()) as sess:
            sess.cursor.execute("SELECT 1")

        self.assertEqual(len(seen_kwargs), 1)
        self.assertEqual(seen_kwargs[0]["port"], 55439)
        self.assertFalse(seen_kwargs[0]["autocommit"])
        self.assertEqual(conns[0].log, ["cursor_enter", "exec:SELECT 1", "cursor_exit", "commit", "close"])

    def test_autocommit_true_rejected_and_closed(self) -> None:
        bad_conn = _FakeConn(autocommit=True)
        connect = build_cl06_psycopg_connect_factory(
            self._spec(),
            password_provider=lambda: "scram-fixture-secret",
            driver_connect=lambda **kw: bad_conn,
        )
        with self.assertRaisesRegex(ValueError, "CL06_AUTOCOMMIT_MUST_BE_FALSE"):
            connect()
        self.assertIn("close", bad_conn.log)

    def test_commit_error_preserves_commit_outcome_unknown(self) -> None:
        conn = _FakeConn(autocommit=False, fail_commit=True)
        connect = build_cl06_psycopg_connect_factory(
            self._spec(),
            password_provider=lambda: "scram-fixture-secret",
            driver_connect=lambda **kw: conn,
        )
        with self.assertRaises(CommitOutcomeUnknown):
            with postgres_transaction(connect, mapping=object()):
                pass
        self.assertNotIn("rollback", conn.log)
        self.assertIn("close", conn.log)

    def test_invalid_inputs_rejected(self) -> None:
        sock = Path(r"C:\AIOS\sock")
        with self.assertRaises(ValueError):
            CL06SocketConnectionSpec(socket_dir=Path("relative/sock"), port=55439, dbname="postgres", user="postgres")
        with self.assertRaises(ValueError):
            CL06SocketConnectionSpec(socket_dir=sock, port=True, dbname="postgres", user="postgres")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            CL06SocketConnectionSpec(socket_dir=sock, port=55439, dbname="host=evil", user="postgres")

    def test_protected_gate_remains_fail_closed(self) -> None:
        connect = build_cl06_psycopg_connect_factory(
            self._spec(),
            password_provider=lambda: "scram-fixture-secret",
            driver_connect=lambda **kw: _FakeConn(),
        )
        with self.assertRaisesRegex(PermissionError, "T1_STRICT_COMMIT_EXPIRY_UNPROVEN_HOLD"):
            protected_postgres_transaction(connect, mapping=object())

    def test_default_driver_path_enforces_pinned_psycopg_and_libpq(self) -> None:
        from unittest.mock import patch

        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError:
            self.skipTest("psycopg 3.3.2 not installed in this Python runtime")

        self.assertEqual(psycopg.__version__, PINNED_PSYCOPG_VERSION)
        self.assertEqual(psycopg.pq.version(), PINNED_LIBPQ_VERSION)

        fake_conn = _FakeConn(autocommit=False)
        connect = build_cl06_psycopg_connect_factory(
            self._spec(),
            password_provider=lambda: "scram-fixture-secret",
        )
        with patch.object(psycopg, "connect", return_value=fake_conn) as m_conn:
            with postgres_transaction(connect, mapping=object()) as sess:
                sess.cursor.execute("SELECT 1")
            m_conn.assert_called_once()
        self.assertEqual(fake_conn.log, ["cursor_enter", "exec:SELECT 1", "cursor_exit", "commit", "close"])

        with patch.object(psycopg, "__version__", "3.0.0"):
            with self.assertRaisesRegex(RuntimeError, "CL06_PSYCOPG_VERSION_MISMATCH"):
                connect()

    def test_verify_cl06_runtime_lock_matches_pinned_candidate_and_rejects_tamper(self):
        import copy
        import json
        from psycopg_connection_factory import verify_cl06_runtime_lock

        lock_path = Path(__file__).with_name("pg16_runtime_lock_candidate.json")
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        verify_cl06_runtime_lock(lock_data)

        tampered_oci = copy.deepcopy(lock_data)
        tampered_oci["raw_oci_artifact_delivery"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "CL06_RUNTIME_LOCK_OCI_MISMATCH"):
            verify_cl06_runtime_lock(tampered_oci)

        tampered_gosu = copy.deepcopy(lock_data)
        tampered_gosu["gosu_and_runtime_proof"]["gosu_invoked_at_runtime"] = True
        with self.assertRaisesRegex(ValueError, "CL06_RUNTIME_LOCK_GOSU_MISMATCH"):
            verify_cl06_runtime_lock(tampered_gosu)

        tampered_pg = copy.deepcopy(lock_data)
        tampered_pg["postgresql"]["tcp_listeners_count"] = 1
        with self.assertRaisesRegex(ValueError, "CL06_RUNTIME_LOCK_PG_MISMATCH"):
            verify_cl06_runtime_lock(tampered_pg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
