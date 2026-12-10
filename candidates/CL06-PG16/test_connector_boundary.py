import importlib.util
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

p = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location(
    "connector", p / os.environ.get("CL06_SOURCE", "canonical_pg16_runtime_connector.py")
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Boundary(unittest.TestCase):
    def runtime(self, base=None):
        with patch.object(m, "verify_package_and_bind_rootfs", return_value={"raw_oci_artifact_delivery": {"readback_verified": True}}):
            r = m.CanonicalPG16Runtime(superuser_password="fixture-only-secret")
        r._started = True
        r._base_rel = "/tmp/fixture"
        r._base_abs = base
        return r

    def run_mock(self):
        return patch.object(
            m.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")
        )

    def test_sql_is_literal_argument_no_shell(self):
        r = self.runtime()
        sql = "SELECT '$() `literal`';"
        with self.run_mock() as run:
            self.assertEqual(r.psql(sql), "ok")
            argv = run.call_args.args[0]
            self.assertNotIn("/bin/sh", argv)
            self.assertEqual(argv[-1], sql)
            self.assertIn("-X", argv)
            self.assertFalse(run.call_args.kwargs["shell"])

    def test_password_not_in_argv(self):
        with self.run_mock() as run:
            self.runtime().psql("SELECT 1")
            self.assertNotIn("fixture-only-secret", " ".join(run.call_args.args[0]))
            self.assertEqual(run.call_args.kwargs["env"]["PGPASSWORD"], "fixture-only-secret")

    def test_conninfo_rejected(self):
        with self.run_mock() as run:
            for name in ("host=outside", "postgresql://outside/db", "--help", "a b"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.runtime().psql("SELECT 1", dbname=name)
            run.assert_not_called()

    def test_invalid_port(self):
        for port in (True, 0, 65536, "55439"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                m.CanonicalPG16Runtime(port=port)

    def test_file_sent_via_stdin_no_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            base = root / "base"
            base.mkdir()
            f = root / "test.sql"
            f.write_bytes(b"SELECT 1;\r\n")
            with self.run_mock() as run, patch.object(m.os, "chown", create=True):
                self.runtime(base).psql_file(f)
                self.assertEqual(run.call_args.args[0][-2:], ["-f", "-"])
                self.assertEqual(run.call_args.kwargs["input"], "SELECT 1;\r\n")
                self.assertEqual(list(base.iterdir()), [])

    def test_failed_stop_preserves_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp) / "base"
            base.mkdir()
            (base / "pgdata").mkdir()
            r = self.runtime(base)

            def fake_run(*args, **kwargs):
                if kwargs.get("check", False):
                    raise subprocess.CalledProcessError(1, args[0])
                return subprocess.CompletedProcess([], 1, "", "stop failed")

            with patch.object(m.subprocess, "run", side_effect=fake_run), self.assertRaises(
                subprocess.CalledProcessError
            ):
                r.stop()
            self.assertTrue(base.exists())
            self.assertTrue(r._started)
            self.assertEqual(r._base_abs, base)

    def test_start_error_keeps_possible_running_state(self):
        r = self.runtime()
        r._started = False
        with patch.object(
            r, "_run_as_pg", side_effect=subprocess.CalledProcessError(1, ["pg_ctl"])
        ), self.assertRaises(subprocess.CalledProcessError):
            r._boot_postmaster()
        self.assertTrue(r._started)

    def test_pgctl_uses_config_no_shell_options(self):
        r = self.runtime()
        r._started = False
        with self.run_mock() as run:
            r._boot_postmaster()
        argv = run.call_args_list[0].args[0]
        self.assertNotIn("/bin/sh", argv)
        self.assertNotIn("-o", argv)
        self.assertEqual(argv[-1], "start")

    def test_non_pg_command_rejected(self):
        with self.run_mock() as run, self.assertRaises(ValueError):
            self.runtime()._run_as_pg(["/bin/echo", "fixture"])
        run.assert_not_called()

    def test_start_rejects_already_allocated(self):
        r = self.runtime()
        with self.assertRaises(RuntimeError):
            r.start()


if __name__ == "__main__":
    unittest.main(verbosity=2)
