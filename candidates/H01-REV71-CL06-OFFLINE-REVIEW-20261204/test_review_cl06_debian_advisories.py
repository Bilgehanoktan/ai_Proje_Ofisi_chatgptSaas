import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from review_cl06_debian_advisories import checked, installed, issue_state, review, unique


def fixture(version='1:2.0-1', source='demo (1:2.0-1)'):
    return ('Package: demo-bin\nStatus: install ok installed\nArchitecture: amd64\n'
            f'Version: {version}\nSource: {source}\nDescription: fixture\n').encode()


class ReviewTests(unittest.TestCase):
    def test_exact_source_version(self):
        row = installed(fixture('2:1.02.185-2', 'lvm2 (2.03.16-2)'), 1)[0]
        self.assertEqual((row['source'], row['source_version']), ('lvm2', '2.03.16-2'))

    def test_bin_nmu_not_guessed(self):
        row = installed(fixture('2.0-1+b1', 'demo'), 1)[0]
        self.assertIsNone(row['source_version'])
        self.assertEqual(review([row], {'demo': {}})[0]['status'], 'HOLD_SOURCE_VERSION_AMBIGUOUS')

    def test_pgdg_not_cleared_by_debian(self):
        row = installed(fixture('16.16-1.pgdg12+1', 'postgresql-16'), 1)[0]
        self.assertEqual(review([row], {'postgresql-16': {}})[0]['status'], 'HOLD_PGDG_VENDOR_REVIEW')

    def test_dpkg_epoch_and_tilde(self):
        self.assertEqual(issue_state('1:1.0-1', {'status':'resolved','fixed_version':'9.9-9'}), 'TRACKER_FIXED_AT_PIN')
        self.assertEqual(issue_state('2.0~rc1-1', {'status':'resolved','fixed_version':'2.0-1'}), 'HOLD_INSTALLED_BELOW_FIX')

    def test_zero_and_unknown(self):
        self.assertEqual(issue_state('1.0', {'status':'resolved','fixed_version':'0'}), 'TRACKER_NOT_AFFECTED')
        self.assertEqual(issue_state('1.0', {'status':'undetermined','fixed_version':'0'}), 'HOLD_TRACKER_UNKNOWN')
        self.assertEqual(issue_state('1.0', {'status':'open','nodsa':'postponed'}), 'HOLD_TRACKER_OPEN')
        self.assertEqual(issue_state('1.0', None), 'HOLD_RELEASE_MISSING')

    def test_missing_source(self):
        self.assertEqual(review(installed(fixture(), 1), {'other':{}})[0]['status'], 'HOLD_NO_SOURCE_RECORD')

    def test_full_issue_mapping(self):
        tracker = {'demo': {'CVE-fixture': {'releases': {'bookworm': {'status':'resolved','fixed_version':'1:2.0-1'}}}}}
        row = review(installed(fixture(), 1), tracker)[0]
        self.assertEqual(row['status'], 'TRACKER_ROWS_REVIEWED_ONLY')
        self.assertEqual(row['findings'][0]['state'], 'TRACKER_FIXED_AT_PIN')

    def test_duplicates_and_count(self):
        with self.assertRaises(ValueError):
            installed(fixture() + b'\n' + fixture(), 2)
        with self.assertRaises(ValueError):
            installed(fixture(), 155)
        with self.assertRaises(ValueError):
            json.loads('{"a":1,"a":2}', object_pairs_hook=unique)

    def test_hash_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'data'
            p.write_bytes(b'abc')
            self.assertEqual(checked(p, hashlib.sha256(b'abc').hexdigest(), 3), b'abc')
            with self.assertRaises(ValueError):
                checked(p, '0'*64, 3)
            with self.assertRaises(ValueError):
                checked(p, hashlib.sha256(b'abc').hexdigest(), 2)


if __name__ == '__main__':
    unittest.main()
