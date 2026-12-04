import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from verify_crates import inspect_archive, git_blob

class ArchiveTests(unittest.TestCase):
    def fixture(self, directory, *, version="1.0.0", license_text=b"fixture license", missing=False, extra=None):
        path = Path(directory) / "sample-1.0.0.crate"
        with tarfile.open(path, "w:gz") as t:
            files = [("sample-1.0.0/Cargo.toml", f'[package]\nname="sample"\nversion="{version}"\nlicense="MIT"\n'.encode())]
            if not missing:
                files.append(("sample-1.0.0/LICENSE-MIT", license_text))
            if extra:
                files.append(extra)
            for name, data in files:
                item = tarfile.TarInfo(name)
                item.size = len(data)
                t.addfile(item, io.BytesIO(data))
        pin = ("1.0.0", hashlib.sha256(path.read_bytes()).hexdigest(), "MIT", {"LICENSE-MIT": git_blob(b"fixture license")})
        return path, pin

    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d)
            self.assertEqual(inspect_archive(path, "sample", pin)["status"], "PASS_ARCHIVE_AND_LICENSE_BYTES")

    def test_hash(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d)
            with self.assertRaisesRegex(ValueError, "SHA256"):
                inspect_archive(path, "sample", (pin[0], "0"*64, *pin[2:]))

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d, version="9.0.0")
            with self.assertRaisesRegex(ValueError, "identity"):
                inspect_archive(path, "sample", pin)

    def test_license_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d, license_text=b"different")
            with self.assertRaisesRegex(ValueError, "license bytes"):
                inspect_archive(path, "sample", pin)

    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d, missing=True)
            with self.assertRaisesRegex(ValueError, "missing"):
                inspect_archive(path, "sample", pin)

    def test_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d, extra=("sample-1.0.0/../bad", b"bad"))
            with self.assertRaisesRegex(ValueError, "unexpected"):
                inspect_archive(path, "sample", pin)

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d, extra=("sample-1.0.0/LICENSE-MIT", b"fixture license"))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                inspect_archive(path, "sample", pin)

    def test_absent(self):
        with tempfile.TemporaryDirectory() as d:
            path, pin = self.fixture(d)
            path.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                inspect_archive(path, "sample", pin)

if __name__ == "__main__":
    unittest.main()
