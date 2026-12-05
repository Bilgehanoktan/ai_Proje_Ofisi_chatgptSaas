import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import stage_cl06_delivery as s


class StageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / 'delivery.zip'
        self.dest = self.root / 'overlay'
        self.keys = {'one.gpg': b'one', 'two.gpg': b'two'}
        for name, data in self.keys.items():
            (self.root / name).write_bytes(data)
        self.package_data = {f'{i}.deb': f'fixture {i}'.encode() for i in range(7)}
        self.write_zip()
        self.result = {'packages': [{'package': str(i), 'filename': f'{i}.deb',
                       'sha256': s.sha(self.package_data[f'{i}.deb']),
                       'bytes': len(self.package_data[f'{i}.deb'])} for i in range(7)]}

    def write_zip(self, extra=None):
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr('InRelease', 'fixture')
            z.writestr('Packages.xz', 'fixture')
            for name, data in self.package_data.items():
                z.writestr('debs/' + name, data)
            if extra:
                z.writestr(*extra)

    def run_stage(self, fail=False):
        with patch.object(s, 'ZIP_SHA256', s.sha(self.archive.read_bytes())), \
             patch.object(s, 'KEYRINGS', {n: s.sha(d) for n, d in self.keys.items()}), \
             patch.object(s.verifier, 'PINS', {str(i): None for i in range(7)}), \
             patch.object(s.verifier, 'main', side_effect=ValueError('signature failure') if fail else None,
                          return_value=self.result), \
             patch.object(s.subprocess, 'check_output', return_value='fixture control'):
            return s.stage(self.archive, self.root, self.dest)

    def test_exact_flat_stage(self):
        report = self.run_stage()
        self.assertEqual(len(list(self.dest.iterdir())), 8)
        self.assertEqual(len((self.dest / 'SHA256SUMS').read_text().splitlines()), 7)
        self.assertEqual(report['overlay_sums_sha256'], s.sha((self.dest / 'SHA256SUMS').read_bytes()))
        self.assertIn('HOLD', report['status'])

    def test_bad_archive(self):
        with self.assertRaisesRegex(ValueError, 'delivery SHA256'):
            s.stage(self.archive, self.root, self.dest)
        self.assertFalse(self.dest.exists())

    def test_bad_keyring(self):
        (self.root / 'one.gpg').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'keyring mismatch'):
            self.run_stage()
        self.assertFalse(self.dest.exists())

    def test_signature_failure(self):
        with self.assertRaisesRegex(ValueError, 'signature failure'):
            self.run_stage(fail=True)
        self.assertFalse(self.dest.exists())

    def test_extra_package(self):
        self.write_zip(('debs/extra.deb', b'extra'))
        with self.assertRaisesRegex(ValueError, 'seven package'):
            self.run_stage()
        self.assertFalse(self.dest.exists())

    def test_changed_package(self):
        self.result['packages'][0]['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'package changed'):
            self.run_stage()
        self.assertFalse(self.dest.exists())

    def test_existing_destination(self):
        self.dest.mkdir()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.run_stage()


if __name__ == '__main__':
    unittest.main()
