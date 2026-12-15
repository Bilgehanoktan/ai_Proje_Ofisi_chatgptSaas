"""Scoped XW1 staged-readback regression; cursor doubles, not physical PG."""
import json
import unittest
from unittest.mock import Mock, patch
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreError, T03StoreConflictError
from app.engines.worktypes import postgres_xw1_excel_engine as engine
from app.engines.worktypes.postgres_xw1_excel_engine import commit_xw1_import_cas_d0, _sha256_bytes, _sha256_obj

class Tests(unittest.TestCase):
    def setUp(self):
        self.scope=T03Scope(tenant_id='tenant',company_id='company',environment_id='dev')
        guard=patch.object(engine, 'verify_t03_rls_context'); guard.start(); self.addCleanup(guard.stop)
        self.rows=[{'a':'42','b':'x'},{'a':'0','b':'ğ'}]
        self.digest=_sha256_obj({'row_count':2,'rows':self.rows})
        self.records=[(i,raw,_sha256_bytes(raw.encode('ascii'))) for i,d in enumerate(self.rows,1) for raw in [json.dumps(d,sort_keys=True,separators=(',',':'),ensure_ascii=True)]]
    def cursor(self, header=None, records=None, result=None):
        c=Mock(); c.connection.autocommit=False
        h=header if header is not None else ('STAGED',2,2,self.digest)
        r=result if result is not None else (3,self.digest)
        # Model the existing CAS database result by statement, not by call order.
        # Original CAS correctly rejects stale/already-imported state but cannot see staged drift.
        def fetchone():
            sql=c.execute.call_args.args[0]
            if sql.startswith('SELECT state, version'): return h
            if sql.startswith('UPDATE '):
                params=c.execute.call_args.args[1]
                if h[0]!='STAGED' or h[1]!=params[4]: return None
                return r
            raise AssertionError(sql)
        c.fetchone.side_effect=fetchone
        c.fetchall.return_value=self.records if records is None else records
        return c
    def call(self,c,version=2,wid='w'):
        return commit_xw1_import_cas_d0(c,scope=self.scope,workbook_id=wid,expected_version=version)
    def no_write(self,c):
        self.assertFalse(any(x.args[0].startswith('UPDATE ') for x in c.execute.call_args_list))
    def reject(self,c,pattern,**kw):
        with self.assertRaisesRegex(T03StoreError,pattern): self.call(c,**kw)
        self.no_write(c)
    def test_valid(self):
        c=self.cursor();out=self.call(c)
        self.assertEqual(out,{'workbook_id':'w','state':'IMPORTED_D0','version':3,'reconciliation_digest':self.digest,'prod_commit_ratified':False})
        self.assertEqual(c.execute.call_count,3)
        self.assertIn('FOR UPDATE',c.execute.call_args_list[0].args[0]);self.assertIn('FOR UPDATE',c.execute.call_args_list[1].args[0]);self.assertEqual(c.execute.call_args.args[1],('tenant','company','dev','w',2,2,self.digest))
    def test_duplicate_dispatch_state(self): self.reject(self.cursor(header=('IMPORTED_D0',3,2,self.digest)),'CAS_VERSION_OR_STATE')
    def test_stale_version(self): self.reject(self.cursor(header=('STAGED',3,2,self.digest)),'CAS_VERSION_OR_STATE')
    def test_bool_version(self): self.reject(self.cursor(),'EXPECTED_VERSION_INVALID',version=True)
    def test_max_version(self): self.reject(self.cursor(),'EXPECTED_VERSION_INVALID',version=2**31-1)
    def test_invalid_id(self): self.reject(self.cursor(),'WORKBOOK_ID_INVALID',wid=' ')
    def test_autocommit(self):
        c=self.cursor();c.connection.autocommit=True;self.reject(c,'TRANSACTION_REQUIRED')
    def test_missing_row(self): self.reject(self.cursor(records=self.records[:1]),'RECONCILIATION_DRIFT')
    def test_reordered(self): self.reject(self.cursor(records=self.records[::-1]),'STAGED_ROW_INVALID')
    def test_bad_row_hash(self): self.reject(self.cursor(records=[(1,self.records[0][1],'sha256:'+'0'*64),self.records[1]]),'STAGED_ROW_DIGEST_MISMATCH')
    def test_self_consistent_changed_row(self):
        raw='{"a":"99","b":"x"}';self.reject(self.cursor(records=[(1,raw,_sha256_bytes(raw.encode())),self.records[1]]),'RECONCILIATION_DRIFT')
    def test_noncanonical_json(self):
        raw='{"b":"x", "a":"42"}';self.reject(self.cursor(records=[(1,raw,_sha256_bytes(raw.encode())),self.records[1]]),'STAGED_ROW_DIGEST_MISMATCH')
    def test_duplicate_json_keys(self):
        raw='{"a":"1","a":"42","b":"x"}';self.reject(self.cursor(records=[(1,raw,_sha256_bytes(raw.encode())),self.records[1]]),'STAGED_ROW_DIGEST_MISMATCH')
    def test_malformed_header(self): self.reject(self.cursor(header=('STAGED',2,True,self.digest)),'STAGED_HEADER_INVALID')
    def test_wrong_return(self):
        c=self.cursor(result=(4,self.digest))
        with self.assertRaisesRegex(T03StoreConflictError,'CAS_VERSION_OR_STATE'):self.call(c)
    def test_wrong_return_digest(self):
        c=self.cursor(result=(3,'sha256:'+'0'*64))
        with self.assertRaisesRegex(T03StoreConflictError,'CAS_VERSION_OR_STATE'):self.call(c)
if __name__=='__main__':unittest.main(verbosity=2)
