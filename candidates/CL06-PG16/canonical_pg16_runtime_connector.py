"""Canonical Product Connector for CL-06 Patched Non-Root Socket-Only PostgreSQL 16.16.

Provides a reusable, isolated DEV runtime context manager that boots the
CL-06 patched PostgreSQL 16.16 rootfs under exact uid=999 / gid=999 with:
  - strict scram-sha-256 authentication (ZERO auth=trust!)
  - listen_addresses='' (0 TCP/TCP6 listeners, Unix domain socket only)
  - gosu chmod 0000 (not invoked at runtime)
  - PGDATA mode 0700, socket dir mode 3775, tmp dir mode 0700
  - restart() support for persistence/readback verification (AG-09)

Classification: ISOLATED_DEV_RUNTIME_CONNECTOR_NOT_PROD_COMMIT.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Iterator

DEFAULT_LOCK_FILE = Path("/mnt/c/AIOS/ag-work-20261209/candidates/CL06-PG16/pg16_runtime_lock_candidate.json")
DEFAULT_OCI_TAR = Path("/mnt/c/Users/BİLGEHAN/AIOS-CL06-OCI-Only-20261209/postgres-16.16-cl06-patched-oci-only.tar")
DEFAULT_ROOTFS = Path("/var/tmp/cl06-oci-only-import-20261209/rootfs")
EXPECTED_POSTGRES_BIN_SHA256 = "9c6a3a0bd45d5e6455674a5e9c8b8910e6ea31eacb70f56a6fc5b93ef79a09a2"
EXPECTED_DPKG_STATUS_SHA256 = "52586d96443d5c32c84c8ba81511bf2acca970db07bb8a53d120905df2cae118"
PG_BIN = "/usr/lib/postgresql/16/bin"
DEFAULT_PORT = 55439


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_rootfs_tree_sha256(rootfs: Path) -> str:
    """Compute deterministic SHA-256 over all entry types, dir/file symlink targets, modes, and uid/gid."""
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(rootfs, followlinks=False):
        dirnames.sort()
        filenames.sort()
        rel_dir = Path(dirpath).relative_to(rootfs).as_posix()
        if rel_dir in ("proc", "dev", "sys") or rel_dir.startswith(("proc/", "dev/", "sys/", "tmp/pg_rw")):
            dirnames[:] = []
            continue
        st_dir = os.lstat(dirpath)
        h.update(
            f"D:{rel_dir}:{stat.S_IMODE(st_dir.st_mode):04o}:{st_dir.st_uid}:{st_dir.st_gid}\n".encode("utf-8")
        )
        # Capture directory symlinks explicitly (os.walk puts dir symlinks in dirnames when followlinks=False)
        kept_dirs = []
        for dn in dirnames:
            dp = Path(dirpath) / dn
            rel_d = dp.relative_to(rootfs).as_posix()
            if rel_d in ("proc", "dev", "sys", "tmp/pg_rw"):
                continue
            if dp.is_symlink():
                st_l = os.lstat(dp)
                h.update(
                    f"LD:{rel_d}->{os.readlink(dp)}:{st_l.st_uid}:{st_l.st_gid}\n".encode("utf-8")
                )
            else:
                kept_dirs.append(dn)
        dirnames[:] = kept_dirs

        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(rootfs).as_posix()
            if rel == "tmp/pg_rw" or rel.startswith("tmp/pg_rw/"):
                continue
            st = os.lstat(p)
            mode = stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode):
                h.update(f"L:{rel}->{os.readlink(p)}:{st.st_uid}:{st.st_gid}\n".encode("utf-8"))
            elif stat.S_ISREG(st.st_mode):
                h.update(f"F:{rel}:{mode:04o}:{st.st_uid}:{st.st_gid}:{_sha256_file(p)}\n".encode("utf-8"))
            else:
                ftype = stat.S_IFMT(st.st_mode)
                h.update(f"S:{rel}:{ftype:o}:{mode:04o}:{st.st_uid}:{st.st_gid}\n".encode("utf-8"))
    return h.hexdigest()


def load_locked_oci_config(lock_file: Path = DEFAULT_LOCK_FILE) -> dict[str, object]:
    if not lock_file.exists():
        raise FileNotFoundError(f"CL06_LOCK_MISSING:{lock_file}")
    data = json.loads(lock_file.read_text(encoding="utf-8"))
    delivery = data.get("raw_oci_artifact_delivery", {})
    if not delivery.get("sha256") or not delivery.get("readback_verified"):
        raise ValueError("CL06_LOCK_UNVERIFIED_OCI_DELIVERY")
    return data


def verify_package_and_bind_rootfs(
    rootfs: Path,
    *,
    lock_file: Path = DEFAULT_LOCK_FILE,
    oci_tar_path: Path = DEFAULT_OCI_TAR,
) -> dict[str, object]:
    """Verify package digest first, then bind only to the verified extracted rootfs."""
    lock_data = load_locked_oci_config(lock_file)
    expected_tar_sha = lock_data["raw_oci_artifact_delivery"]["sha256"]
    if not oci_tar_path.exists():
        raise FileNotFoundError(f"CL06_PACKAGE_TAR_MISSING:{oci_tar_path}")
    actual_tar_sha = _sha256_file(oci_tar_path)
    if actual_tar_sha != expected_tar_sha:
        raise ValueError(
            f"CL06_PACKAGE_DIGEST_MISMATCH:actual={actual_tar_sha} expected={expected_tar_sha}"
        )

    if rootfs.resolve() != DEFAULT_ROOTFS.resolve():
        raise ValueError(f"CL06_UNVERIFIED_ROOTFS_PATH:{rootfs}")

    pg_bin_file = rootfs / "usr/lib/postgresql/16/bin/postgres"
    dpkg_status = rootfs / "var/lib/dpkg/status"
    if not pg_bin_file.exists():
        raise FileNotFoundError(f"CL06_ROOTFS_MISSING_POSTGRES:{rootfs}")
    if not dpkg_status.exists():
        raise FileNotFoundError(f"CL06_ROOTFS_INVALID_LAYOUT:{rootfs}")

    actual_pg_sha = _sha256_file(pg_bin_file)
    if actual_pg_sha != EXPECTED_POSTGRES_BIN_SHA256:
        raise ValueError(
            f"CL06_ROOTFS_IDENTITY_MISMATCH:actual_pg={actual_pg_sha} expected_pg={EXPECTED_POSTGRES_BIN_SHA256}"
        )
    actual_dpkg_sha = _sha256_file(dpkg_status)
    if actual_dpkg_sha != EXPECTED_DPKG_STATUS_SHA256:
        raise ValueError(
            f"CL06_ROOTFS_CONTENT_TAMPERED:actual_dpkg={actual_dpkg_sha} expected_dpkg={EXPECTED_DPKG_STATUS_SHA256}"
        )
    expected_tree_sha = lock_data["raw_oci_artifact_delivery"].get("rootfs_tree_sha256")
    if not expected_tree_sha:
        raise ValueError("CL06_LOCK_MISSING_ROOTFS_TREE_SHA256")
    actual_tree_sha = compute_rootfs_tree_sha256(rootfs)
    if actual_tree_sha != expected_tree_sha:
        raise ValueError(
            f"CL06_ROOTFS_TREE_DIGEST_MISMATCH:actual={actual_tree_sha} expected={expected_tree_sha}"
        )
    return lock_data


class CanonicalPG16Runtime:
    """Manages an isolated non-root socket-only PostgreSQL 16.16 instance with scram-sha-256."""

    def __init__(
        self,
        rootfs: Path = DEFAULT_ROOTFS,
        port: int = DEFAULT_PORT,
        superuser_password: str | None = None,
        lock_file: Path = DEFAULT_LOCK_FILE,
        oci_tar_path: Path = DEFAULT_OCI_TAR,
    ):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("INVALID_PG_PORT")
        self.lock_data = verify_package_and_bind_rootfs(
            rootfs, lock_file=lock_file, oci_tar_path=oci_tar_path
        )
        self.rootfs = rootfs
        self.port = port
        self.superuser_password = superuser_password or secrets.token_hex(24)
        self._base_rel = ""
        self._base_abs: Path | None = None
        self._started = False

    def _run_as_pg(
        self,
        argv: list[str],
        *,
        check: bool = True,
        pgpassword: str | None = None,
        stdin: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if type(argv) is not list or not argv or any(type(arg) is not str for arg in argv):
            raise TypeError("INVALID_PG_ARGV")
        if argv[0] not in {f"{PG_BIN}/{name}" for name in ("initdb", "pg_ctl", "pg_isready", "psql")}:
            raise ValueError("INVALID_PG_EXECUTABLE")
        env = {
            "PATH": f"{PG_BIN}:/usr/bin:/bin",
            "TMPDIR": f"{self._base_rel}/tmp",
            "LC_ALL": "C",
        }
        if pgpassword is not None:
            env["PGPASSWORD"] = pgpassword
        chroot_bin = shutil.which("chroot", path="/usr/sbin:/usr/bin:/sbin:/bin") or "/usr/sbin/chroot"
        return subprocess.run(
            [
                chroot_bin, str(self.rootfs),
                "/usr/bin/setpriv", "--reuid=999", "--regid=999", "--clear-groups",
                *argv,
            ],
            env=env,
            input=stdin,
            text=True,
            capture_output=True,
            check=check,
            shell=False,
        )

    @staticmethod
    def _validate_psql_identity(user: str, dbname: str) -> None:
        # libpq treats dbname strings containing '=' or URI prefixes as
        # connection parameters. The current DEV fixtures use simple identifiers.
        for value in (user, dbname):
            if type(value) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", value):
                raise ValueError("INVALID_PG_IDENTITY")

    def start(self) -> dict[str, object]:
        if self._base_abs is not None or self._started:
            raise RuntimeError("PG16_RUNTIME_ALREADY_ALLOCATED")
        pg_bin_file = self.rootfs / "usr/lib/postgresql/16/bin/postgres"
        if not pg_bin_file.exists():
            raise FileNotFoundError(f"CL06_ROOTFS_MISSING_POSTGRES:{self.rootfs}")
        if not (self.rootfs / "var/lib/dpkg/status").exists():
            raise FileNotFoundError(f"CL06_ROOTFS_INVALID_LAYOUT:{self.rootfs}")

        # Prepare separate writable runtime directory outside the read-only image rootfs
        rw_base = Path(tempfile.mkdtemp(prefix="aios_pg16_rw_", dir="/var/tmp"))
        self._base_abs = rw_base
        self._base_rel = "/tmp/pg_rw"

        pgdata = rw_base / "pgdata"
        sockdir = rw_base / "sock"
        tmpdir = rw_base / "tmp"
        for d, mode in ((pgdata, 0o700), (sockdir, 0o3775), (tmpdir, 0o700)):
            d.mkdir(mode=mode)
            os.chown(d, 999, 999)
            os.chmod(d, mode)
        os.chown(rw_base, 999, 999)
        os.chmod(rw_base, 0o755)

        # Ensure mount target exists on rootfs, then remount rootfs read-only and bind RW runtime dir
        rw_mount = self.rootfs / "tmp/pg_rw"
        rw_mount.mkdir(parents=True, exist_ok=True)
        subprocess.check_call(["mount", "--bind", str(self.rootfs), str(self.rootfs)])
        subprocess.check_call(["mount", "-o", "remount,ro,bind", str(self.rootfs)])
        subprocess.check_call(["mount", "-t", "proc", "proc", str(self.rootfs / "proc")])
        subprocess.check_call(["mount", "--bind", "/dev", str(self.rootfs / "dev")])
        subprocess.check_call(["mount", "--bind", "/dev/shm", str(self.rootfs / "dev/shm")])
        subprocess.check_call(["mount", "--bind", str(rw_base), str(rw_mount)])

        pwfile = rw_base / "superuser.pw"
        pwfile.write_text(self.superuser_password + "\n", encoding="utf-8")
        os.chown(pwfile, 999, 999)
        os.chmod(pwfile, 0o600)

        rel_pgdata = f"{self._base_rel}/pgdata"
        rel_sock = f"{self._base_rel}/sock"
        rel_pwfile = f"{self._base_rel}/superuser.pw"

        try:
            self._run_as_pg(
                [
                    f"{PG_BIN}/initdb", "-D", rel_pgdata, "-U", "postgres",
                    "--auth=scram-sha-256", f"--pwfile={rel_pwfile}",
                    "--encoding=UTF8", "--no-locale",
                ]
            )
        finally:
            if pwfile.exists():
                pwfile.unlink()

        # Enforce strict socket-only scram-sha-256 pg_hba.conf (zero trust)
        (pgdata / "pg_hba.conf").write_text(
            "local all all scram-sha-256\n", encoding="utf-8"
        )
        os.chown(pgdata / "pg_hba.conf", 999, 999)
        os.chmod(pgdata / "pg_hba.conf", 0o600)

        (pgdata / "postgresql.auto.conf").write_text(
            f"listen_addresses = ''\n"
            f"unix_socket_directories = '{rel_sock}'\n"
            f"port = {self.port}\n"
            f"password_encryption = 'scram-sha-256'\n"
            f"logging_collector = off\n",
            encoding="utf-8",
        )
        os.chown(pgdata / "postgresql.auto.conf", 999, 999)

        self._boot_postmaster()
        return self.healthcheck()

    def _boot_postmaster(self) -> None:
        rel_pgdata = f"{self._base_rel}/pgdata"
        rel_sock = f"{self._base_rel}/sock"
        # pg_ctl may launch a server and then return an error. Retain the
        # possibly-running state so stop() cannot silently delete PGDATA.
        self._started = True
        # Configuration is already written to postgresql.auto.conf; no -o shell string.
        self._run_as_pg(
            [f"{PG_BIN}/pg_ctl", "-D", rel_pgdata, "-l", f"{self._base_rel}/pg.log", "start"]
        )
        for _ in range(30):
            r = self._run_as_pg(
                [f"{PG_BIN}/pg_isready", "-h", rel_sock, "-p", str(self.port), "-U", "postgres"],
                check=False,
            )
            if r.returncode == 0:
                return
            time.sleep(0.2)
        raise RuntimeError("CL-06 PG16 did not become ready in time")

    def restart(self) -> dict[str, object]:
        """Stop and restart PostgreSQL preserving PGDATA (AG-09 durability verification)."""
        if not self._started:
            raise RuntimeError("PG16 runtime is not started")
        self._run_as_pg([f"{PG_BIN}/pg_ctl", "-D", f"{self._base_rel}/pgdata", "-m", "fast", "stop"])
        self._started = False
        self._boot_postmaster()
        return self.healthcheck()

    def psql(
        self,
        sql: str,
        *,
        user: str = "postgres",
        password: str | None = None,
        dbname: str = "postgres",
    ) -> str:
        if not self._started:
            raise RuntimeError("PG16 runtime is not started")
        pw = self.superuser_password if (password is None and user == "postgres") else password
        rel_sock = f"{self._base_rel}/sock"
        self._validate_psql_identity(user, dbname)
        res = self._run_as_pg(
            [
                f"{PG_BIN}/psql", "-X", "-w", "-h", rel_sock, "-p", str(self.port),
                "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql,
            ],
            pgpassword=pw,
        )
        return res.stdout.strip()

    def psql_file(
        self,
        host_sql_path: Path,
        *,
        user: str = "postgres",
        password: str | None = None,
        dbname: str = "postgres",
    ) -> str:
        if not self._started or self._base_abs is None:
            raise RuntimeError("PG16 runtime is not started")
        pw = self.superuser_password if (password is None and user == "postgres") else password
        self._validate_psql_identity(user, dbname)
        rel_sock = f"{self._base_rel}/sock"
        # The existing DEV SQL inputs are standalone UTF-8 scripts. Do not
        # copy a caller-selected basename into the running server directory.
        sql = host_sql_path.read_bytes().decode("utf-8", errors="strict")
        res = self._run_as_pg(
            [
                f"{PG_BIN}/psql", "-X", "-w", "-h", rel_sock, "-p", str(self.port),
                "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-f", "-",
            ],
            pgpassword=pw,
            stdin=sql,
        )
        return res.stdout.strip()

    def healthcheck(self) -> dict[str, object]:
        ver = self.psql("SELECT version();")
        cur_user = self.psql("SELECT current_user;")
        inet_addr = self.psql("SELECT COALESCE(inet_server_addr()::text, 'UNIX_SOCKET_ONLY');")
        listen = self.psql("SHOW listen_addresses;")
        pw_enc = self.psql("SHOW password_encryption;")
        return {
            "version": ver,
            "current_user": cur_user,
            "inet_server_addr": inet_addr,
            "listen_addresses": listen,
            "password_encryption": pw_enc,
            "auth_method": "scram-sha-256",
            "trust_auth_disabled": True,
            "socket_only_verified": inet_addr == "UNIX_SOCKET_ONLY" and listen == "",
            "port": self.port,
            "uid": 999,
            "gid": 999,
        }

    def stop(self) -> None:
        if self._started and self._base_rel:
            self._run_as_pg(
                [f"{PG_BIN}/pg_ctl", "-D", f"{self._base_rel}/pgdata", "-m", "fast", "stop"]
            )
            self._started = False
        rw_mount = self.rootfs / "tmp/pg_rw"
        subprocess.run(["umount", "-l", str(rw_mount)], check=False, capture_output=True)
        subprocess.run(["umount", "-l", str(self.rootfs)], check=False, capture_output=True)
        if self._base_abs and self._base_abs.exists():
            shutil.rmtree(self._base_abs)
            self._base_abs = None
            self._base_rel = ""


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
    # Enforce package + rootfs identity BEFORE any unshare, mount, or PostgreSQL start
    verify_package_and_bind_rootfs(DEFAULT_ROOTFS)

    if os.environ.get("CL06_CONN_UNSHARE") != "1":
        env = os.environ.copy()
        env["CL06_CONN_UNSHARE"] = "1"
        return subprocess.call(
            ["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env
        )

    subprocess.check_call(["ip", "link", "set", "lo", "up"])

    repo = Path("/mnt/c/AIOS/ag-work-20261209")
    out_file = repo / "evidence/antigravity-20261209/CL06_CANONICAL_PG16_CONNECTOR_PROOF_20261209.json"
    with open_canonical_pg16() as pg:
        hc = pg.healthcheck()

        # AG-02 negative auth tests: wrong password, no password, nonexistent role MUST fail
        neg_auth = {}
        for label, usr, pw in (
            ("wrong_password_rejected", "postgres", "wrong-secret-password"),
            ("empty_password_rejected", "postgres", ""),
            ("unknown_role_rejected", "unregistered_role", "any-password"),
        ):
            try:
                pg.psql("SELECT 1;", user=usr, password=pw)
                neg_auth[label] = False
            except subprocess.CalledProcessError:
                neg_auth[label] = True

        pw_a = secrets.token_hex(16)
        pw_b = secrets.token_hex(16)
        pg.psql(
            f"CREATE ROLE t03_run_a LOGIN PASSWORD '{pw_a}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            f"CREATE ROLE t03_run_b LOGIN PASSWORD '{pw_b}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
        )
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
        all_neg_ok = all(neg_auth.values())
        result = {
            "status": "PASS" if (hc["socket_only_verified"] and all_neg_ok and tbl_count == 9 and rls_count == 8) else "FAIL",
            "classification": "ISOLATED_DEV_CANONICAL_PG16_CONNECTOR_PROOF",
            "healthcheck": hc,
            "ag02_scram_negative_auth_tests": neg_auth,
            "t03_a1_tables_created": tbl_count,
            "t03_a1_enable_force_rls_tables": rls_count,
        }
    out_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
