"""Isolated DEV psycopg-compatible connection factory candidate for CL-06 PG 16.16.

Contract alignment:
  - Targets app.core.transaction.postgres_session.postgres_transaction(connect, mapping)
    (D0 diagnostic path only; never touches or bypasses protected_postgres_transaction).
  - Enforces Unix domain socket only (host must be an absolute directory path, zero TCP),
    strict SCRAM-SHA-256 credentials via callable provider (no plaintext password attribute),
    valid port (1..65535), safe PostgreSQL identifiers for user/dbname, and autocommit=False.
  - Never uses psql subprocesses as a fake DB-API facade.
  - Classification: ISOLATED_DEV_DBAPI_FACTORY_CANDIDATE_PENDING_MI01_MI02_MI04_SIGNOFF.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Callable

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
PINNED_PSYCOPG_VERSION = "3.3.2"
PINNED_LIBPQ_VERSION = 180007
PINNED_PG_VERSION = "16.16-1.pgdg12+1"
PINNED_OCI_TAR_SHA256 = "26f779c5f14daefe32b1bba52a7da9bd844f378491f76e1614a55190fc7a1665"
PINNED_OCI_MANIFEST_DIGEST = "sha256:a83b371c10ea6aafaf247344cac7f404c5cf3bb6d0a46b4e53ac34c2f8ab1f7a"
PINNED_ROOTFS_TREE_SHA256 = "3cecf247ca9373ff608bf81eb76fbdfe663073cc45ea45dd58d39bda9b5d4c67"
PINNED_GOSU_SHA256 = "b1892636c281590f34bc63c1118f058cd9de66c4ea463772e3909672d8b302ac"


def verify_cl06_runtime_lock(lock_data: dict[str, Any]) -> None:
    """Fail-closed verification of immutable CL-06 PG 16.16 OCI/runtime lock metadata."""
    if type(lock_data) is not dict:
        raise ValueError("CL06_RUNTIME_LOCK_INVALID_TYPE")
    pg = lock_data.get("postgresql")
    oci = lock_data.get("raw_oci_artifact_delivery")
    integ = lock_data.get("oci_integrity")
    gosu = lock_data.get("gosu_and_runtime_proof")
    if not all(type(x) is dict for x in (pg, oci, integ, gosu)):
        raise ValueError("CL06_RUNTIME_LOCK_MISSING_SECTIONS")
    if (
        pg.get("version") != PINNED_PG_VERSION
        or pg.get("socket_only") is not True
        or pg.get("runtime_uid") != 999
        or pg.get("runtime_gid") != 999
        or pg.get("tcp_listeners_count") != 0
        or pg.get("tcp6_listeners_count") != 0
    ):
        raise ValueError("CL06_RUNTIME_LOCK_PG_MISMATCH")
    if (
        oci.get("sha256") != PINNED_OCI_TAR_SHA256
        or oci.get("rootfs_tree_sha256") != PINNED_ROOTFS_TREE_SHA256
    ):
        raise ValueError("CL06_RUNTIME_LOCK_OCI_MISMATCH")
    if integ.get("patched_manifest_digest") != PINNED_OCI_MANIFEST_DIGEST:
        raise ValueError("CL06_RUNTIME_LOCK_MANIFEST_MISMATCH")
    if (
        gosu.get("gosu_sha256") != PINNED_GOSU_SHA256
        or gosu.get("gosu_chmod_0000_boot_verified") is not True
        or gosu.get("gosu_invoked_at_runtime") is not False
    ):
        raise ValueError("CL06_RUNTIME_LOCK_GOSU_MISMATCH")


def _validate_identifier(value: str, label: str) -> str:
    if type(value) is not str or not _IDENT_RE.fullmatch(value):
        raise ValueError(f"CL06_INVALID_{label}")
    return value


def _validate_port(port: int) -> int:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("CL06_INVALID_PORT")
    return port


def _validate_socket_dir(socket_dir: Path) -> Path:
    if not isinstance(socket_dir, Path) or not socket_dir.is_absolute():
        raise ValueError("CL06_SOCKET_DIR_MUST_BE_ABSOLUTE_PATH")
    return socket_dir


@dataclass(frozen=True)
class CL06SocketConnectionSpec:
    """Immutable connection specification for CL-06 Unix-socket SCRAM-SHA-256 PG 16.16."""

    socket_dir: Path
    port: int
    dbname: str
    user: str
    connect_timeout: int = 5

    def __post_init__(self) -> None:
        _validate_socket_dir(self.socket_dir)
        _validate_port(self.port)
        _validate_identifier(self.dbname, "DBNAME")
        _validate_identifier(self.user, "USER")
        if type(self.connect_timeout) is not int or not 1 <= self.connect_timeout <= 60:
            raise ValueError("CL06_INVALID_CONNECT_TIMEOUT")


def _default_driver_connect(**kwargs: Any) -> Any:
    """Use the single pinned psycopg v3 / libpq driver; never fall back to psycopg2 or psql."""
    try:
        import psycopg  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("CL06_PSYCOPG_DRIVER_NOT_INSTALLED") from exc

    actual_psycopg = getattr(psycopg, "__version__", "")
    if actual_psycopg != PINNED_PSYCOPG_VERSION:
        raise RuntimeError(
            f"CL06_PSYCOPG_VERSION_MISMATCH:actual={actual_psycopg} expected={PINNED_PSYCOPG_VERSION}"
        )
    actual_libpq = psycopg.pq.version()
    if actual_libpq != PINNED_LIBPQ_VERSION:
        raise RuntimeError(
            f"CL06_LIBPQ_VERSION_MISMATCH:actual={actual_libpq} expected={PINNED_LIBPQ_VERSION}"
        )
    return psycopg.connect(**kwargs)


def _default_live_runtime_identity_probe(conn: Any) -> tuple[str, str, Any]:
    """Query live PostgreSQL process runtime identity (distinct from static JSON lock metadata)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT current_setting('server_version'), current_setting('listen_addresses'), inet_server_addr()"
        )
        row = cur.fetchone()
    # Leave connection IDLE so callers can execute SET TRANSACTION ISOLATION LEVEL cleanly.
    conn.rollback()
    if not isinstance(row, tuple) or len(row) != 3:
        raise RuntimeError("CL06_LIVE_RUNTIME_IDENTITY_UNAVAILABLE")
    return row


def verify_live_pg_runtime_identity(
    conn: Any,
    *,
    probe: Callable[[Any], tuple[str, str, Any]] | None = None,
) -> None:
    """Verify the running PostgreSQL process matches immutable PG 16.16 socket-only identity."""
    fn = probe or _default_live_runtime_identity_probe
    server_version, listen_addresses, inet_addr = fn(conn)
    if (
        type(server_version) is not str
        or not server_version.startswith("16.16")
        or type(listen_addresses) is not str
        or listen_addresses != ""
        or inet_addr is not None
    ):
        raise RuntimeError(
            f"CL06_LIVE_RUNTIME_IDENTITY_MISMATCH:version={server_version!r},listen={listen_addresses!r},inet={inet_addr!r}"
        )


def build_cl06_psycopg_connect_factory(
    spec: CL06SocketConnectionSpec,
    *,
    password_provider: Callable[[], str],
    runtime_lock: dict[str, Any],
    driver_connect: Callable[..., Any] | None = None,
    runtime_identity_probe: Callable[[Any], tuple[str, str, Any]] | None = None,
) -> Callable[[], Any]:
    """Return a zero-arg connect() callable compatible with postgres_transaction(connect, mapping).

    Mandatory fail-closed gates:
      1. Static immutable OCI/runtime lock JSON metadata verified via verify_cl06_runtime_lock().
      2. Live PostgreSQL process identity (16.16, listen_addresses='', inet_server_addr IS NULL)
         verified on every connection via verify_live_pg_runtime_identity().
    """
    if type(spec) is not CL06SocketConnectionSpec:
        raise TypeError("CL06_INVALID_SPEC_TYPE")
    if not callable(password_provider):
        raise TypeError("CL06_PASSWORD_PROVIDER_NOT_CALLABLE")
    # Mandatory static lock verification before returning any connection factory.
    verify_cl06_runtime_lock(runtime_lock)
    if runtime_identity_probe is not None and not callable(runtime_identity_probe):
        raise TypeError("CL06_RUNTIME_IDENTITY_PROBE_NOT_CALLABLE")
    connector = driver_connect or _default_driver_connect

    def _connect() -> Any:
        pw = password_provider()
        if type(pw) is not str or not pw:
            raise ValueError("CL06_EMPTY_SCRAM_PASSWORD")
        conn = connector(
            host=str(spec.socket_dir),
            port=spec.port,
            dbname=spec.dbname,
            user=spec.user,
            password=pw,
            connect_timeout=spec.connect_timeout,
            autocommit=False,
        )
        # Verify DB-API contract required by postgres_session.postgres_transaction
        for attr in ("cursor", "commit", "rollback", "close"):
            if not callable(getattr(conn, attr, None)):
                raise TypeError(f"CL06_DBAPI_CONTRACT_MISSING:{attr}")
        if getattr(conn, "autocommit", True) is not False:
            try:
                conn.close()
            finally:
                raise ValueError("CL06_AUTOCOMMIT_MUST_BE_FALSE")
        try:
            verify_live_pg_runtime_identity(conn, probe=runtime_identity_probe)
        except BaseException:
            try:
                conn.close()
            finally:
                raise
        return conn

    return _connect
