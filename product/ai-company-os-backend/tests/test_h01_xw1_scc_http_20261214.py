"""D0 Tarjan SCC, persisted formula key and HTTP workload boundary regressions."""
import unittest
from unittest.mock import Mock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.planned_26_router import router
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreConflictError
from app.engines.worktypes import postgres_xw1_excel_engine as x
from test_h01_worktype_http_boundary_20261214 import workbook

class SCCBoundary(unittest.TestCase):
    def test_partition_deterministic(self):
        g={'C1':['A1','D1'],'A1':['B1'],'B1':['A1'],'D1':['C1'],'E1':['Z1'],'F1':['F1']}
        want=[['A1','B1'],['C1','D1'],['E1'],['F1']]
        self.assertEqual(x.formula_strongly_connected_components(g),want)
        self.assertEqual(x.formula_strongly_connected_components(dict(reversed(list(g.items())))),want)
    def test_cross_component_edge_not_a_cycle(self):
        g={'A1':['B1','C1'],'B1':['C1'],'C1':['D1'],'E1':['B1']}
        self.assertEqual(x.formula_strongly_connected_components(g),[['A1'],['B1'],['C1'],['E1']])
    def test_cycle_component_error(self):
        with self.assertRaisesRegex(T03StoreConflictError,'FORMULA_CYCLE_DETECTED:A1,B1,C1'):
            x.parse_formula_ast_and_check_cycles({'C1':'=A1','A1':'=B1','B1':'=C1'})
    def test_approval_normalizes_keys_before_persist(self):
        cur=Mock(); cur.fetchone.return_value=(2,)
        with patch.object(x,'verify_t03_rls_context'):
            out=x.approve_xw1_mapping_and_formulas(cur,scope=T03Scope('t','c','e'),workbook_id='w',approver_principal_id='p',column_mapping={'a':'b'},formulas={'$c$1':'=A1+B1'})
        self.assertEqual(out['formula_count'],1)
        self.assertEqual(cur.execute.call_args_list[1].args[1][4:6],('C1','=A1+B1'))
    def test_http_limit_boundary_and_no_release(self):
        app=FastAPI();app.include_router(router)
        with TestClient(app,raise_server_exceptions=False) as client:
            for n,code in ((1024,200),(1025,422)):
                with self.subTest(n=n):
                    r=client.post('/api/v1/worktypes/xw1/validate',json={'ooxml_base64':workbook(),'formulas':{f'A{i}':f'=A{i+1}' for i in range(1,n+1)}})
                    self.assertEqual(r.status_code,code)
                    self.assertEqual(r.headers['cache-control'],'no-store')
                    if code==200: self.assertFalse(r.json()['release_allowed'])
                    else: self.assertEqual(r.json()['reason'],'XW1_03_FORMULA_GRAPH_TOO_DEEP')
    def test_http_subsecond_hold(self):
        app=FastAPI();app.include_router(router)
        with TestClient(app,raise_server_exceptions=False) as client:
            r=client.post('/api/v1/worktypes/obligation/deadline',json={'due_local_iso':'2026-03-20T10:00:00.500','tz_name':'Europe/Berlin'})
            self.assertEqual(r.status_code,422)
            self.assertEqual(r.json()['reason'],'OBL_03_SUBSECOND_UNSUPPORTED')

if __name__=='__main__': unittest.main()
