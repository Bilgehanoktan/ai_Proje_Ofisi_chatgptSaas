import hashlib
import io
import struct
import unittest
import warnings
import zipfile
from review_cl06_edb1873 import pe_exports, inventory, compare, DLLS


def fixture(machine=0x8664, forward=False):
    b=bytearray(1024)
    def w(fmt,off,val):struct.pack_into(fmt,b,off,val)
    b[:2]=b'MZ';w('<I',60,64);b[64:68]=b'PE\0\0'
    w('<H',68,machine);w('<H',70,1);w('<H',84,120);w('<H',86,0x2000)
    o=88;w('<H',o,0x20b);w('<I',o+108,1);w('<I',o+112,0x1000);w('<I',o+116,100)
    s=o+120
    for j,v in [(8,512),(12,0x1000),(16,512),(20,512)]:w('<I',s+j,v)
    d=512
    for j,v in [(20,1),(24,1),(28,0x1040),(32,0x1044),(36,0x1048)]:w('<I',d+j,v)
    w('<I',576,0x1050 if forward else 0x1100);w('<I',580,0x1060);w('<H',584,0)
    b[608:615]=b'PQtest\0'
    return bytes(b)


def archive(extra=None, omit=None):
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z:
        for name in DLLS:
            if name!=omit:z.writestr('pgsql/bin/'+name,fixture())
        if extra:z.writestr(extra,fixture())
    f.seek(0)
    return zipfile.ZipFile(f)


class NativeReview(unittest.TestCase):
    def test_direct_export(self):self.assertEqual(pe_exports(fixture()),{'PQtest':'direct'})
    def test_forwarded(self):self.assertEqual(pe_exports(fixture(forward=True)),{'PQtest':'forwarded'})
    def test_non_x64(self):
        with self.assertRaisesRegex(ValueError,'NOT_AMD64'):pe_exports(fixture(0x14c))
    def test_truncated(self):
        with self.assertRaises(ValueError):pe_exports(fixture()[:200])
    def test_inventory(self):
        with archive() as z:self.assertEqual(len(inventory(z,{})),5)
    def test_pin_mismatch(self):
        with archive() as z,self.assertRaisesRegex(ValueError,'DLL_HASH_MISMATCH'):inventory(z,{'libpq.dll':'0'*64})
    def test_missing(self):
        with archive(omit='libpq.dll') as z,self.assertRaisesRegex(ValueError,'MISSING_OR_AMBIGUOUS'):inventory(z,{})
    def test_case_collision(self):
        with archive(extra='PGSQL/BIN/LIBPQ.DLL') as z,self.assertRaisesRegex(ValueError,'MISSING_OR_AMBIGUOUS'):inventory(z,{})
    def test_compare(self):
        result=compare({'libpq.dll':{'exports':{'a':'direct','b':'forwarded'}}},['a','b','c'])
        self.assertEqual(result,{'required':3,'direct_match':1,'missing':['c'],'forwarded':['b']})


if __name__=='__main__':unittest.main()
