"""D0 formula parser/graph regression; not original F02 Excel oracle."""
import unittest
from app.core.transaction.postgres_t03_workitem_store import T03StoreError, T03StoreConflictError
from app.engines.worktypes.postgres_xw1_excel_engine import parse_formula_ast as parse, parse_formula_ast_and_check_cycles as graph

class FormulaBoundary(unittest.TestCase):
    def test_candidate_original_string_range(self):
        p = parse('=IF(A1>0, "B1", SUM(C1:C3))')
        self.assertEqual(p['ast']['func'], 'IF')
        self.assertEqual(p['dependencies'], ['A1','C1','C2','C3'])
    def test_allowed_functions(self):
        for f in ('SUM','MIN','MAX','COUNT','IF','ABS','ROUND'):
            with self.subTest(f=f): self.assertEqual(parse(f'={f}(A1,1)')['ast']['func'], f)
    def test_unknown_volatile(self):
        for f in ('NOW','TODAY','RAND','UNKNOWN','_xlfn.SUM','LOG10'):
            with self.subTest(f=f), self.assertRaisesRegex(T03StoreError,'FORMULA_UNSUPPORTED'): parse(f'={f}()')
    def test_forbidden_dynamic(self):
        for f in ('WEBSERVICE','HYPERLINK','INDIRECT','OFFSET'):
            with self.subTest(f=f), self.assertRaisesRegex(T03StoreError,'FORBIDDEN_FORMULA_FUNCTION'): parse(f'={f}("A1")')
    def test_unsupported_operator_external_and_names(self):
        for f in ('=A1^2','=Sheet2!A1','=[book.xlsx]A1','=unknown_name','=A1%'):
            with self.subTest(f=f), self.assertRaises(T03StoreError): parse(f)
    def test_absolute_refs_and_whitespace(self):
        self.assertEqual(parse('=SUM($a$1:$A$3) + $B$2  ')['dependencies'],['A1','A2','A3','B2'])
    def test_precedence(self):
        p=parse('=A1+B1*C1')['ast']; self.assertEqual(p['op'],'+'); self.assertEqual(p['right']['op'],'*')
    def test_cycle_two_three_and_range(self):
        for g in ({'A1':'=B1','B1':'=A1'},{'A1':'=B1','B1':'=C1','C1':'=A1'},{'A2':'=SUM(A1:A3)'}, {'$a$1':'=A1'}):
            with self.subTest(g=g), self.assertRaisesRegex(T03StoreConflictError,'FORMULA_CYCLE'): graph(g)
    def test_duplicate_normalized_key(self):
        with self.assertRaisesRegex(T03StoreConflictError,'DUPLICATE_FORMULA_CELL'): graph({'A1':'=1','$a$1':'=2'})
    def test_bad_input(self):
        for g in ([], {1:'=1'},{'A0':'=1'},{'XFE1':'=1'},{'A1':None}):
            with self.subTest(g=g), self.assertRaises(T03StoreError): graph(g)
    def test_invalid_range(self):
        for f in ('=SUM(XFD1:XFE1)','=SUM(A1:A1025)'):
            with self.subTest(f=f), self.assertRaises(T03StoreError): parse(f)
    def test_long_dag(self):
        g={f'A{i}':f'=A{i+1}' for i in range(1,2001)}
        self.assertEqual(len(graph(g)),2000)
        g['A2001']='=A1'
        with self.assertRaises(T03StoreConflictError): graph(g)
    def test_token_limit_and_invalid_syntax(self):
        for f in ('=SUM(A1,B1','=A1+','=()','='+'('*80+'A1'+')'*80, '='+'1'*4097):
            with self.subTest(f=f), self.assertRaises(T03StoreError): parse(f)
    def test_no_formula_execution_or_cached_result(self):
        p=parse('=1/0'); self.assertEqual(p['ast']['op'],'/'); self.assertNotIn('result',p)

if __name__=='__main__': unittest.main(verbosity=2)
