import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from inventory_cl06_image import overlay, packages, STATUS, DOC


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def layer(self, entries):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as tf:
            for name, data in entries:
                t = tarfile.TarInfo(name)
                if isinstance(data, tuple):
                    t.type = tarfile.SYMTYPE
                    t.linkname = data[0]
                    tf.addfile(t)
                else:
                    t.size = len(data)
                    tf.addfile(t, io.BytesIO(data))
        raw = buf.getvalue()
        h = hashlib.sha256(raw).hexdigest()
        (self.root / h).write_bytes(raw)
        return h, len(raw)

    def status(self, version='16.16-1.pgdg12+1'):
        return ('Package: postgresql-16\nStatus: install ok installed\nArchitecture: amd64\nVersion: '+version+'\n\n').encode()

    def test_new_layer_overwrites_status(self):
        a = self.layer([(STATUS, self.status('16.15')), (DOC+'/postgresql-16/copyright', b'old')])
        b = self.layer([(STATUS, self.status()), (DOC+'/postgresql-16/copyright', b'new')])
        state, _ = overlay(self.root, [a,b])
        self.assertEqual(packages(state[STATUS])[0]['version'], '16.16-1.pgdg12+1')
        self.assertEqual(state[DOC+'/postgresql-16/copyright'], b'new')

    def test_whiteout_removes_lower_only(self):
        path = DOC+'/postgresql-16/copyright'
        a = self.layer([(STATUS,self.status()),(path,b'old')])
        b = self.layer([(path,b'new'),(DOC+'/postgresql-16/.wh.copyright',b'')])
        state,_ = overlay(self.root,[a,b])
        self.assertEqual(state[path],b'new')

    def test_opaque_removes_old_copyright(self):
        path = DOC+'/postgresql-16/copyright'
        a = self.layer([(STATUS,self.status()),(path,b'old')])
        b = self.layer([(DOC+'/postgresql-16/.wh..wh..opq',b'')])
        state,_ = overlay(self.root,[a,b])
        self.assertNotIn(path,state)

    def test_link_is_not_read(self):
        a = self.layer([(STATUS,self.status())])
        b = self.layer([(STATUS,('/etc/passwd',))])
        with self.assertRaisesRegex(ValueError,'DPKG_STATUS_MISSING_OR_LINK'):
            overlay(self.root,[a,b])

    def test_traversal_rejected(self):
        a = self.layer([(STATUS,self.status()),('../escape',b'x')])
        with self.assertRaisesRegex(ValueError,'UNSAFE_TAR_PATH'):
            overlay(self.root,[a])

    def test_duplicate_package_rejected(self):
        with self.assertRaisesRegex(ValueError,'DUPLICATE_PACKAGE_ID'):
            packages(self.status()+self.status())


if __name__ == '__main__': unittest.main()
