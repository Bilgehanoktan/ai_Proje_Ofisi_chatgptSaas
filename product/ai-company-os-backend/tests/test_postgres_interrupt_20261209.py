"""E02-10: cancellation at the D0 transaction boundary, not protected PG proof."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock

from app.core.transaction.postgres_session import postgres_transaction, CommitOutcomeUnknown


class Cancelled(BaseException):
    pass


class InterruptBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock(autocommit=False)

    def test_interrupt_during_commit_is_unknown(self):
        for interruption in (KeyboardInterrupt, Cancelled):
            with self.subTest(interruption=interruption):
                self.connection.reset_mock()
                self.connection.commit.side_effect = interruption('lost commit response')
                with self.assertRaisesRegex(CommitOutcomeUnknown, 'T1_COMMIT_OUTCOME_UNKNOWN') as err:
                    with postgres_transaction(lambda: self.connection, None):
                        pass
                self.assertIsInstance(err.exception.__cause__, interruption)
                self.connection.rollback.assert_not_called()
                self.connection.close.assert_called_once()

    def test_interrupt_after_commit_is_unknown(self):
        self.connection.close.side_effect = Cancelled('cleanup interrupted')
        with self.assertRaisesRegex(CommitOutcomeUnknown, 'T1_CLOSE_AFTER_COMMIT_RECONCILE'):
            with postgres_transaction(lambda: self.connection, None):
                pass
        self.connection.commit.assert_called_once()
        self.connection.rollback.assert_not_called()

    def test_cleanup_does_not_mask_primary_failure(self):
        self.connection.rollback.side_effect = Cancelled('rollback interrupted')
        self.connection.close.side_effect = KeyboardInterrupt('close interrupted')
        with self.assertRaisesRegex(ValueError, 'write failed'):
            with postgres_transaction(lambda: self.connection, None):
                raise ValueError('write failed')
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()
        self.connection.close.assert_called_once()

    def test_cleanup_does_not_mask_unknown(self):
        self.connection.commit.side_effect = OSError('lost response')
        self.connection.close.side_effect = Cancelled('close interrupted')
        with self.assertRaisesRegex(CommitOutcomeUnknown, 'T1_COMMIT_OUTCOME_UNKNOWN'):
            with postgres_transaction(lambda: self.connection, None):
                pass
        self.connection.rollback.assert_not_called()

    def test_precommit_cancellation_stays_original(self):
        with self.assertRaises(Cancelled):
            with postgres_transaction(lambda: self.connection, None):
                raise Cancelled('before commit')
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_durable_sqlite_commit_then_interruption(self):
        # Exercise the actual persisted outcome with the existing transport.
        # SQLite is a local fixture, not proof of PostgreSQL isolation or authority.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE effects (id TEXT PRIMARY KEY)')

            class Connection:
                autocommit = False
                def __init__(self):
                    self.db = sqlite3.connect(path)
                    self.rollback_count = 0
                def cursor(self):
                    from contextlib import closing
                    return closing(self.db.cursor())
                def commit(self):
                    self.db.commit()
                    raise Cancelled('after durable write')
                def rollback(self):
                    self.rollback_count += 1
                    self.db.rollback()
                def close(self):
                    self.db.close()

            conn = Connection()
            with self.assertRaises(CommitOutcomeUnknown):
                with postgres_transaction(lambda: conn, None) as session:
                    session.cursor.execute('INSERT INTO effects VALUES (?)', ('fixture-id',))
            self.assertEqual(conn.rollback_count, 0)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT id FROM effects').fetchall(), [('fixture-id',)])
