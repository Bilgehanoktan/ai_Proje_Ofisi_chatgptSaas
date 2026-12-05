import hashlib
import io
import struct
import unittest
import warnings
import zipfile
from review_cl06_edb1873 import pe_exports, inventory, compare, DLLS, pe_imports, static_closure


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


def import_fixture(delay=False, ordinal=False, bad_name=False, terminated=True):
    b=bytearray(2048)
    def w(fmt,off,val):struct.pack_into(fmt,b,off,val)
    b[:2]=b'MZ';w('<I',60,64);b[64:68]=b'PE\0\0'
    w('<H',68,0x8664);w('<H',70,1);w('<H',84,240);w('<H',86,0x2000)
    o=88;w('<H',o,0x20b);w('<I',o+108,16)
    i=13 if delay else 1; width=32 if delay else 20
    w('<I',o+112+i*8,0x1000);w('<I',o+116+i*8,width*(2 if terminated else 1))
    for j,v in [(8,1536),(12,0x1000),(16,1536),(20,512)]:w('<I',o+240+j,v)
    if delay:struct.pack_into('<8I',b,512,1,0x1100,0,0x1200,0x1200,0,0,0)
    else:struct.pack_into('<5I',b,512,0x1200,0,0,0x1100,0x1200)
    name=b'../bad.dll\0' if bad_name else b'libpq.dll\0'; b[768:768+len(name)]=name
    w('<Q',1024,(1<<63)|7 if ordinal else 0x1300)
    b[1282:1289]=b'PQtest\0'
    return bytes(b)


class ImportsReview(unittest.TestCase):
    def test_normal_import(self):self.assertEqual(pe_imports(import_fixture()),[{'kind':'normal','module':'libpq.dll','symbols':[{'name':'PQtest'}]}])
    def test_delay_import(self):self.assertEqual(pe_imports(import_fixture(delay=True))[0]['kind'],'delay')
    def test_ordinal(self):self.assertEqual(pe_imports(import_fixture(ordinal=True))[0]['symbols'],[{'ordinal':7}])
    def test_path_rejected(self):
        with self.assertRaisesRegex(ValueError,'IMPORT_MODULE_NAME'):pe_imports(import_fixture(bad_name=True))
    def test_unterminated(self):
        with self.assertRaisesRegex(ValueError,'IMPORT_DIRECTORY_UNTERMINATED'):pe_imports(import_fixture(terminated=False))
    def test_truncation(self):
        with self.assertRaises(ValueError):pe_imports(import_fixture()[:700])
    def test_closure_internal_external(self):
        rows={'libpq.dll':{'exports':{'PQtest':'direct'},'imports':[]},'client.dll':{'exports':{},'imports':pe_imports(import_fixture())+[{'kind':'normal','module':'kernel32.dll','symbols':[{'name':'GetLastError'}]}]}}
        r=static_closure(rows);self.assertEqual(r['internal_direct_matches'],1);self.assertEqual(r['external_modules_unresolved'],['kernel32.dll']);self.assertEqual(r['status'],'HOLD')
    def test_closure_forwarded_or_ordinal_pending(self):
        rows={'libpq.dll':{'exports':{'PQtest':'forwarded'},'imports':[]},'client.dll':{'exports':{},'imports':pe_imports(import_fixture())+pe_imports(import_fixture(ordinal=True))}}
        self.assertEqual(len(static_closure(rows)['internal_unresolved']),2)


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
