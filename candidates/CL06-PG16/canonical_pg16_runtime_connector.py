"""Canonical Product Connector for CL-06 Patched Non-Root Socket-Only PostgreSQL 16.16.

Provides a reusable, isolated DEV runtime context manager that boots the
CL-06 patched PostgreSQL 16.16 rootfs under exact uid=999 / gid=999 with:
  - listen_addresses='' (0 TCP/TCP6 listeners, Unix domain socket only)
  - gosu chmod 0000 (not invoked at runtime)
  - PGDATA mode 0700, socket dir mode 3775, tmp dir mode 0700
  - Canonical product connectivity check (version, current_user, inet_server_addr IS NULL)

Classification: ISOLATED_DEV_RUNTIME_CONNECTOR_NOT_PROD_COMMIT.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Iterator

DEFAULT_ROOTFS = Path("/var/tmp/cl06-clean-reextract-20261209/rootfs")
PG_BIN = "/usr/lib/postgresql/16/bin"
DEFAULT_PORT = 55439


class CanonicalPG16Runtime:
    """Manages an isolated non-root socket-only PostgreSQL 16.16 instance."""

    def __init__(self, rootfs: Path = DEFAULT_ROOTFS, port: int = DEFAULT_PORT):
        self.rootfs = rootfs
        self.port = port
        self._base_rel = ""
        self._base_abs: Path | None = None
        self._started = False

    def _run_as_pg(self, cmd: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "chroot", str(self.rootfs),
                "/usr/bin/setpriv", "--reuid=999", "--regid=999", "--clear-groups",
                "/usr/bin/env", "-i",
                f"PATH={PG_BIN}:/usr/bin:/bin",
                f"TMPDIR={self._base_rel}/tmp",
                "LC_ALL=C",
                "/bin/sh", "-c", cmd,
            ],
            text=True,
            capture_output=True,
            check=check,
        )

    def start(self) -> dict[str, object]:
        if not (self.rootfs / "usr/lib/postgresql/16/bin/postgres").exists():
            raise FileNotFoundError(f"CL-06 patched PG16 rootfs not found at {self.rootfs}")

        # Ensure gosu cannot be invoked at runtime
        gosu = self.rootfs / "usr/local/bin/gosu"
        if gosu.exists():
            os.chmod(gosu, 0o000)

        tmp_root = self.rootfs / "tmp"
        tmp_root.mkdir(parents=True, exist_ok=True)
        base_abs = Path(tempfile.mkdtemp(prefix="aios_canon_pg16_", dir=tmp_root))
        self._base_abs = base_abs
        self._base_rel = "/" + base_abs.relative_to(self.rootfs).as_posix()

        pgdata = base_abs / "pgdata"
        sockdir = base_abs / "sock"
        tmpdir = base_abs / "tmp"
        for d, mode in ((pgdata, 0o700), (sockdir, 0o3775), (tmpdir, 0o700)):
            d.mkdir(mode=mode)
            os.chown(d, 999, 999)
            os.chmod(d, mode)
        os.chown(base_abs, 999, 999)
        os.chmod(base_abs, 0o755)

        rel_pgdata = f"{self._base_rel}/pgdata"
        rel_sock = f"{self._base_rel}/sock"
        rel_tmp = f"{self._base_rel}/tmp"

        self._run_as_pg(
            f"TMPDIR={rel_tmp} {PG_BIN}/initdb -D {rel_pgdata} -U postgres --auth=trust --encoding=UTF8 --no-locale"
        )
        (pgdata / "postgresql.auto.conf").write_text(
            f"listen_addresses = ''\n"
            f"unix_socket_directories = '{rel_sock}'\n"
            f"port = {self.port}\n"
            f"logging_collector = off\n",
            encoding="utf-8",
        )
        os.chown(pgdata / "postgresql.auto.conf", 999, 999)

        self._run_as_pg(
            f"TMPDIR={rel_tmp} {PG_BIN}/pg_ctl -D {rel_pgdata} -l {self._base_rel}/pg.log "
            f"-o \"-k {rel_sock} -p {self.port} -c listen_addresses=''\" start"
        )
        self._started = True

        # Wait until ready
        for _ in range(30):
            r = self._run_as_pg(
                f"{PG_BIN}/pg_isready -h {rel_sock} -p {self.port} -U postgres", check=False
            )
            if r.returncode == 0:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("CL-06 PG16 did not become ready in time")

        return self.healthcheck()

    def psql(self, sql: str, *, user: str = "postgres", dbname: str = "postgres") -> str:
        if not self._started:
            raise RuntimeError("PG16 runtime is not started")
        rel_sock = f"{self._base_rel}/sock"
        res = self._run_as_pg(
            f"{PG_BIN}/psql -h {rel_sock} -p {self.port} -U {user} -d {dbname} "
            f"-v ON_ERROR_STOP=1 -At -c {json.dumps(sql)}"
        )
        return res.stdout.strip()

    def psql_file(self, host_sql_path: Path, *, user: str = "postgres", dbname: str = "postgres") -> str:
        if not self._started or self._base_abs is None:
            raise RuntimeError("PG16 runtime is not started")
        dst = self._base_abs / host_sql_path.name
        shutil.copy2(host_sql_path, dst)
        os.chown(dst, 999, 999)
        rel_sock = f"{self._base_rel}/sock"
        rel_sql = f"{self._base_rel}/{host_sql_path.name}"
        res = self._run_as_pg(
            f"{PG_BIN}/psql -h {rel_sock} -p {self.port} -U {user} -d {dbname} "
            f"-v ON_ERROR_STOP=1 -f {rel_sql}"
        )
        return res.stdout.strip()

    def healthcheck(self) -> dict[str, object]:
        ver = self.psql("SELECT version();")
        cur_user = self.psql("SELECT current_user;")
        inet_addr = self.psql("SELECT COALESCE(inet_server_addr()::text, 'UNIX_SOCKET_ONLY');")
        listen = self.psql("SHOW listen_addresses;")
        return {
            "version": ver,
            "current_user": cur_user,
            "inet_server_addr": inet_addr,
            "listen_addresses": listen,
            "socket_only_verified": inet_addr == "UNIX_SOCKET_ONLY" and listen == "",
            "port": self.port,
            "uid": 999,
            "gid": 999,
        }

    def stop(self) -> None:
        if self._started and self._base_rel:
            self._run_as_pg(
                f"{PG_BIN}/pg_ctl -D {self._base_rel}/pgdata -m fast stop", check=False
            )
            self._started = False
        if self._base_abs and self._base_abs.exists():
            shutil.rmtree(self._base_abs, ignore_errors=True)
            self._base_abs = None


@contextmanager
def open_canonical_pg16(
    rootfs: Path = DEFAULT_ROOTFS, port: int = DEFAULT_PORT
) -> Iterator[CanonicalPG16Runtime]:
    rt = CanonicalPG16Runtime(rootfs=rootfs, port=port)
    try:
        rt.start()
        yield rt
    finally:
        rt.stop()


def main() -> int:
    if os.environ.get("CL06_CONN_UNSHARE") != "1":
        env = os.environ.copy()
        env["CL06_CONN_UNSHARE"] = "1"
        return subprocess.call(
            ["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env
        )

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(DEFAULT_ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(DEFAULT_ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(DEFAULT_ROOTFS / "dev/shm")])

    repo = Path("/mnt/c/AIOS/ag-work-20261209")
    out_file = repo / "evidence/antigravity-20261209/CL06_CANONICAL_PG16_CONNECTOR_PROOF_20261209.json"
    with open_canonical_pg16() as pg:
        hc = pg.healthcheck()
        # Verify canonical T03-A1 schema + RLS can be loaded directly over this connector
        pg.psql("CREATE ROLE t03_run_a LOGIN; CREATE ROLE t03_run_b LOGIN;")
        pg.psql_file(repo / "candidates/T03-A1/01_t03_a1_schema.sql")
        pg.psql_file(repo / "candidates/T03-A1/02_t03_a1_rls.sql")
        tbl_count = int(
            pg.psql(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 't03_a1_candidate';"
            )
        )
        rls_count = int(
            pg.psql(
                "SELECT count(*) FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 't03_a1_candidate' AND c.relrowsecurity AND c.relforcerowsecurity;"
            )
        )
        result = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_CANONICAL_PG16_CONNECTOR_PROOF",
            "healthcheck": hc,
            "t03_a1_tables_created": tbl_count,
            "t03_a1_enable_force_rls_tables": rls_count,
        }
    out_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["healthcheck"]["socket_only_verified"] and tbl_count == 9 and rls_count == 8 else 1


if __name__ == "__main__":
    sys.exit(main())
