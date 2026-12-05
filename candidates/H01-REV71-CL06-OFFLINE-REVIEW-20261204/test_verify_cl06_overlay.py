import lzma
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
import verify_cl06_overlay as v


class OverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.debs = cls.root / 'debs'
        cls.debs.mkdir()
        rows = []
        for name, (arch, source, version) in v.PINS.items():
            folder = cls.root / name / 'DEBIAN'
            folder.mkdir(parents=True)
            (folder / 'control').write_text(f'Package: {name}\nVersion: {version}\nArchitecture: {arch}\nSource: {source}\nMaintainer: Fixture <fixture@example.invalid>\nDescription: Synthetic test only\n')
            deb = cls.debs / (name + '.deb')
            subprocess.run(['dpkg-deb', '--build', str(folder.parent), str(deb)], check=True, stdout=subprocess.DEVNULL)
            data = deb.read_bytes()
            rows.append(f'Package: {name}\nVersion: {version}\nArchitecture: {arch}\nSource: {source}\nFilename: pool/{deb.name}\nSize: {len(data)}\nSHA256: {v.digest(data)}\n')
        cls.text = '\n'.join(rows)
        cls.index = lzma.compress(cls.text.encode())
        cls.now = datetime.now(timezone.utc)
        cls.release = f'Origin: Debian\nCodename: bookworm-security\nDate: {format_datetime(cls.now - timedelta(hours=1))}\nValid-Until: {format_datetime(cls.now + timedelta(hours=1))}\nSHA256:\n {v.digest(cls.index)} {len(cls.index)} {v.INDEX}\n'

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exact_seven(self):
        v.verify_release(self.release, self.index, self.now)
        self.assertEqual(len(v.verify_packages(self.index, self.debs)), 7)

    def test_wrong_archive(self):
        with self.assertRaises(ValueError):
            v.verify_release(self.release.replace('bookworm-security', 'trixie-security'), self.index, self.now)

    def test_expired(self):
        with self.assertRaises(ValueError):
            v.verify_release(self.release, self.index, self.now + timedelta(days=1))

    def test_index_tamper(self):
        with self.assertRaises(ValueError):
            v.verify_release(self.release, self.index + b'x', self.now)

    def test_duplicate_package(self):
        with self.assertRaises(ValueError):
            v.verify_packages(lzma.compress((self.text + '\n' + self.text).encode()), self.debs)

    def test_missing_package(self):
        with self.assertRaises(ValueError):
            v.verify_packages(lzma.compress(self.text.replace('Package: zlib1g', 'Package: missing').encode()), self.debs)

    def test_tamper_deb(self):
        file = self.debs / 'zlib1g.deb'
        data = file.read_bytes()
        try:
            file.write_bytes(data + b'x')
            with self.assertRaises(ValueError):
                v.verify_packages(self.index, self.debs)
        finally:
            file.write_bytes(data)

    def test_unexpected_deb(self):
        file = self.debs / 'unexpected.deb'
        try:
            file.write_bytes(b'fixture')
            with self.assertRaises(ValueError):
                v.verify_packages(self.index, self.debs)
        finally:
            file.unlink()

    def test_signed_fixture_chain_and_wrong_signer(self):
        # Temporary fixture key; production fingerprint stays pinned in source.
        home = self.root / 'gpg-home'
        home.mkdir(mode=0o700)
        cmd = ['gpg', '--homedir', str(home), '--batch', '--pinentry-mode', 'loopback', '--passphrase', '']
        subprocess.run(cmd + ['--quick-generate-key', 'CL06 Fixture <fixture@example.invalid>', 'ed25519', 'sign', '1d'], check=True, capture_output=True)
        keys = subprocess.check_output(cmd + ['--with-colons', '--list-keys'], text=True)
        fingerprint = next(line.split(':')[9] for line in keys.splitlines() if line.startswith('fpr:'))
        keyring = self.root / 'fixture.gpg'
        keyring.write_bytes(subprocess.check_output(cmd + ['--export', fingerprint]))
        release = self.root / 'Release'
        release.write_text(self.release)
        signed = self.root / 'InRelease'
        subprocess.run(cmd + ['--yes', '--output', str(signed), '--clearsign', str(release)], check=True, capture_output=True)
        (self.root / 'Packages.xz').write_bytes(self.index)
        with self.assertRaisesRegex(ValueError, 'wrong signing key'):
            v.main(self.root, keyring)
        with patch.object(v, 'KEY', fingerprint):
            self.assertEqual(len(v.main(self.root, keyring)['packages']), 7)
            signed.write_bytes(signed.read_bytes().replace(b'Origin: Debian', b'Origin: Tampered'))
            with self.assertRaises(subprocess.CalledProcessError):
                v.main(self.root, keyring)

    def test_unsigned_fails(self):
        (self.root / 'InRelease').write_text(self.release)
        with self.assertRaises(subprocess.CalledProcessError):
            v.main(self.root, Path('/usr/share/keyrings/debian-archive-bookworm-security-automatic.pgp'))


if __name__ == '__main__':
    unittest.main()
