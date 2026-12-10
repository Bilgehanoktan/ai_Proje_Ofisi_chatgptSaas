"""Single isolated DEV CL-06 physical verification via real product postgres_transaction + psycopg 3.3.2.
Writes 1 synthetic event using restricted SCRAM role over dedicated Unix socket,
then reads it back via a separate fresh psycopg connection (proving distinct pg_backend_pid).
No secrets are printed or persisted. No migration, no protected COMMIT bypass, no PROD.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys

REPO = Path("/mnt/c/AIOS/ag-work-20261209")
sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))
sys.path.insert(0, str(REPO / "product/ai-company-os-backend"))

import psycopg  # type: ignore[import-not-found]
from app.core.transaction.postgres_session import (
    postgres_transaction,
    protected_postgres_transaction,
)
from canonical_pg16_runtime_connector import open_canonical_pg16
from psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    PINNED_LIBPQ_VERSION,
    PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)


def main() -> int:
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    role_name = "cl06_d0_event_rw"
    role_pw = secrets.token_hex(24)
    event_id = "evt-cl06-d0-single-20261210-001"
    payload_digest = "sha256:" + hashlib.sha256(b"cl06-single-synthetic-d0-event").hexdigest()

    try:
        with open_canonical_pg16() as pg:
            assert pg._base_abs is not None
            sock_dir = pg._base_abs / "sock"

            # Provision restricted SCRAM test role + isolated probe table (superuser only for setup)
            pg.psql(
                f"CREATE ROLE {role_name} LOGIN PASSWORD '{role_pw}' "
                f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            )
            pg.psql(
                "CREATE TABLE cl06_d0_probe_events ("
                "  event_id TEXT PRIMARY KEY,"
                "  payload_digest TEXT NOT NULL,"
                "  created_by TEXT NOT NULL DEFAULT current_user"
                ");"
            )
            pg.psql(f"REVOKE ALL ON TABLE cl06_d0_probe_events FROM PUBLIC;")
            pg.psql(f"GRANT SELECT, INSERT ON TABLE cl06_d0_probe_events TO {role_name};")

            spec = CL06SocketConnectionSpec(
                socket_dir=sock_dir,
                port=pg.port,
                dbname="postgres",
                user=role_name,
            )
            connect = build_cl06_psycopg_connect_factory(
                spec,
                password_provider=lambda: role_pw,
            )

            # 1) Write 1 synthetic event via real product postgres_transaction (autocommit=False, real COMMIT)
            with postgres_transaction(connect, mapping=object()) as sess:
                sess.cursor.execute(
                    "SELECT pg_backend_pid(), current_user, COALESCE(inet_server_addr()::text, 'UNIX_SOCKET_ONLY')"
                )
                write_pid, write_user, write_addr = sess.cursor.fetchone()
                sess.cursor.execute(
                    "INSERT INTO cl06_d0_probe_events (event_id, payload_digest) VALUES (%s, %s)",
                    (event_id, payload_digest),
                )

            # 2) Read back via a separate fresh psycopg connection
            read_conn = connect()
            try:
                with read_conn.cursor() as cur:
                    cur.execute(
                        "SELECT pg_backend_pid(), current_user, COALESCE(inet_server_addr()::text, 'UNIX_SOCKET_ONLY')"
                    )
                    read_pid, read_user, read_addr = cur.fetchone()
                    cur.execute(
                        "SELECT event_id, payload_digest, created_by FROM cl06_d0_probe_events WHERE event_id = %s",
                        (event_id,),
                    )
                    row = cur.fetchone()
            finally:
                read_conn.close()

            # 3) Negative SCRAM test via real psycopg default driver path
            bad_connect = build_cl06_psycopg_connect_factory(
                spec,
                password_provider=lambda: "wrong-scram-password",
            )
            wrong_pw_rejected = False
            try:
                c_bad = bad_connect()
                c_bad.close()
            except psycopg.OperationalError:
                wrong_pw_rejected = True

            # 4) Verify protected_postgres_transaction remains fail-closed
            protected_denied = False
            try:
                protected_postgres_transaction(connect, mapping=object())
            except PermissionError as exc:
                protected_denied = "T1_STRICT_COMMIT_EXPIRY_UNPROVEN_HOLD" in str(exc)

            result = {
                "status": "PASS"
                if (
                    row == (event_id, payload_digest, role_name)
                    and write_pid != read_pid
                    and write_user == role_name
                    and read_user == role_name
                    and write_addr == "UNIX_SOCKET_ONLY"
                    and read_addr == "UNIX_SOCKET_ONLY"
                    and wrong_pw_rejected
                    and protected_denied
                )
                else "FAIL",
                "driver": {
                    "psycopg_version": psycopg.__version__,
                    "pinned_psycopg_version": PINNED_PSYCOPG_VERSION,
                    "libpq_version": psycopg.pq.version(),
                    "pinned_libpq_version": PINNED_LIBPQ_VERSION,
                    "default_driver_path_used": True,
                },
                "write_connection": {
                    "via": "app.core.transaction.postgres_session.postgres_transaction",
                    "pg_backend_pid": write_pid,
                    "current_user": write_user,
                    "inet_server_addr": write_addr,
                    "autocommit": False,
                },
                "readback_connection": {
                    "via": "separate_fresh_psycopg_connect",
                    "pg_backend_pid": read_pid,
                    "distinct_connection_verified": write_pid != read_pid,
                    "current_user": read_user,
                    "inet_server_addr": read_addr,
                    "row_readback": {
                        "event_id": row[0] if row else None,
                        "payload_digest": row[1] if row else None,
                        "created_by": row[2] if row else None,
                    },
                    "exact_match": row == (event_id, payload_digest, role_name),
                },
                "scram_wrong_password_rejected_by_psycopg": wrong_pw_rejected,
                "protected_postgres_transaction_remains_denied": protected_denied,
                "socket_dir_ephemeral_pattern": "/var/tmp/aios_pg16_rw_*/sock",
                "port": pg.port,
                "credential_persisted": False,
            }
    finally:
        role_pw = ""

    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
