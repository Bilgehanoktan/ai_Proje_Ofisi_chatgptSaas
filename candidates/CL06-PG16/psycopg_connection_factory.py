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
    """Resolve an installed real psycopg (v3) or psycopg2 driver; never fall back to psql."""
    try:
        import psycopg  # type: ignore[import-not-found]

        return psycopg.connect(**kwargs)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore[import-not-found]

        conn = psycopg2.connect(**kwargs)
        conn.autocommit = False
        return conn
    except ImportError as exc:
        raise RuntimeError("CL06_PSYCOPG_DRIVER_NOT_INSTALLED") from exc


def build_cl06_psycopg_connect_factory(
    spec: CL06SocketConnectionSpec,
    *,
    password_provider: Callable[[], str],
    driver_connect: Callable[..., Any] | None = None,
) -> Callable[[], Any]:
    """Return a zero-arg connect() callable compatible with postgres_transaction(connect, mapping).

    Each invocation opens a fresh dedicated DB-API connection with autocommit=False.
    """
    if not callable(password_provider):
        raise TypeError("CL06_PASSWORD_PROVIDER_NOT_CALLABLE")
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
        return conn

    return _connect
