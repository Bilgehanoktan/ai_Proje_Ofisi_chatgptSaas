import unittest
from inventory_cl06_image import overlay, packages, STATUS, DOC
from test_inventory_cl06_image import InventoryTests


class PathTests(unittest.TestCase):
    setUp = InventoryTests.setUp
    layer = InventoryTests.layer
    status = InventoryTests.status

    def test_literal_systemd_path(self):
        a = self.layer([(STATUS, self.status()), (r'usr/lib/systemd/system/dev-disk-by\x2duuid.device', b'unit')])
        state, _ = overlay(self.root, [a])
        self.assertEqual(packages(state[STATUS])[0]['package'], 'postgresql-16')

    def test_literal_duplicate_still_rejected(self):
        p = r'usr/lib/systemd/system/dev-disk-by\x2duuid.device'
        a = self.layer([(STATUS, self.status()), (p,b'a'), (p,b'b')])
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_LAYER_PATH'):
            overlay(self.root,[a])

    def test_literal_in_metadata_rejected(self):
        a = self.layer([(STATUS,self.status()), (DOC+r'/a\b/copyright',b'x')])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])

    def test_literal_whiteout_rejected(self):
        a = self.layer([(STATUS,self.status()), (r'usr/lib/systemd/system/.wh.a\b',b'')])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])

    def test_literal_traversal_rejected(self):
        a = self.layer([(STATUS,self.status()), (r'usr/lib/systemd/system/../a\b',b'x')])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])

    def test_literal_symlink_rejected(self):
        a = self.layer([(STATUS,self.status()), (r'usr/lib/systemd/system/a\b',('/etc/passwd',))])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])

    def test_literal_outside_systemd_rejected(self):
        a = self.layer([(STATUS,self.status()), (r'var/lib/dpkg/a\b',b'x')])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])
