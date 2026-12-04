import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from inventory_cl06_image import DOC, STATUS, overlay, packages
from review_cl06_copyright_aliases import resolve, normalize_target


class AliasTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.status = b'Package: libgcc-s1\nStatus: install ok installed\nArchitecture: amd64\nVersion: 12.2-1+b1\nSource: gcc-12 (12.2-1)\n\n'
        self.alias = DOC+'/libgcc-s1'
        self.target = DOC+'/gcc-12-base/copyright'

    def layer(self, entries):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as tf:
            for name, data in entries:
                m = tarfile.TarInfo(name)
                if isinstance(data, tuple):
                    m.type, m.linkname = data
                    tf.addfile(m)
                else:
                    m.size = len(data)
                    tf.addfile(m, io.BytesIO(data))
        raw = buf.getvalue(); h = hashlib.sha256(raw).hexdigest()
        (self.root/h).write_bytes(raw)
        return h, len(raw)

    def base(self, link):
        return self.layer([(STATUS,self.status),(self.alias,(tarfile.SYMTYPE,link)),(self.target,b'license')])

    def lookup(self, *layers):
        observed = {}
        state, kinds = overlay(self.root, layers, observed=observed)
        return resolve(self.alias+'/copyright', state, kinds, observed), observed

    def test_directory_alias_and_source(self):
        a = self.base('gcc-12-base')
        proof, obs = self.lookup(a)
        self.assertEqual(proof['resolved_path'], self.target)
        self.assertEqual(proof['sha256'], hashlib.sha256(b'license').hexdigest())
        self.assertEqual(proof['links'][0]['layer'], a[0])
        self.assertEqual(obs['layers'][0]['logical_members'],3)
        self.assertEqual(packages(self.status,include_source=True)[0]['source_version'],'12.2-1')
        self.assertNotIn('source_version',packages(self.status)[0])

    def test_file_alias_relative(self):
        a = self.layer([(STATUS,self.status),(self.alias+'/copyright',(tarfile.SYMTYPE,'../gcc-12-base/copyright')),(self.target,b'license')])
        self.assertEqual(self.lookup(a)[0]['resolved_path'],self.target)

    def test_absolute_inside_root(self):
        self.assertEqual(self.lookup(self.base('/'+DOC+'/gcc-12-base'))[0]['resolved_path'],self.target)

    def test_escape_and_internal_parent(self):
        for target in ('/etc','../../etc','gcc-12-base/../gcc-12-base'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.lookup(self.base(target))

    def test_cycle(self):
        with self.assertRaisesRegex(ValueError,'DOC_LINK_CYCLE'):
            self.lookup(self.base('libgcc-s1'))

    def test_hardlink_hold(self):
        a = self.layer([(STATUS,self.status),(self.alias,(tarfile.LNKTYPE,DOC+'/gcc-12-base')),(self.target,b'license')])
        with self.assertRaisesRegex(ValueError,'HARDLINK_OR_UNKNOWN_HOLD'):
            self.lookup(a)

    def test_whiteout_removes_link(self):
        a = self.base('gcc-12-base')
        b = self.layer([(DOC+'/.wh.libgcc-s1',b'')])
        with self.assertRaisesRegex(ValueError,'COPYRIGHT_NOT_REGULAR_OR_MISSING'):
            self.lookup(a,b)

    def test_target_replaced(self):
        a = self.base('gcc-12-base'); b = self.layer([(self.target,b'new')])
        proof, _ = self.lookup(a,b)
        self.assertEqual(proof['layer'],b[0]); self.assertEqual(proof['sha256'],hashlib.sha256(b'new').hexdigest())

    def test_opaque_removes_target(self):
        a = self.base('gcc-12-base'); b = self.layer([(DOC+'/gcc-12-base/.wh..wh..opq',b'')])
        with self.assertRaisesRegex(ValueError,'COPYRIGHT_NOT_REGULAR_OR_MISSING'):
            self.lookup(a,b)

    def test_literal_systemd_member_counted(self):
        a = self.layer([(STATUS,self.status),(self.alias,(tarfile.SYMTYPE,'gcc-12-base')),(self.target,b'license'),(r'usr/lib/systemd/system/dev-disk-by\x2duuid.device',b'unit')])
        self.assertEqual(self.lookup(a)[1]['layers'][0]['logical_members'],4)

if __name__ == '__main__': unittest.main()
