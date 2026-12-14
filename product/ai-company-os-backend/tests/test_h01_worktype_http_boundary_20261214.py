"""Actual mounted D0 router HTTP tests; no DB, full app or external effects."""
import base64
import io
import unittest
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.planned_26_router import router


def workbook():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('xl/workbook.xml', '<workbook/>')
    return base64.b64encode(buf.getvalue()).decode('ascii')


class WorktypeHTTPBoundary(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)

    def x(self, **kw):
        return self.client.post('/api/v1/worktypes/xw1/validate', json={'ooxml_base64': workbook(), **kw})

    def o(self, **kw):
        return self.client.post('/api/v1/worktypes/obligation/deadline', json=kw)

    def reject(self, response, code=422):
        self.assertEqual(response.status_code, code, response.text)
        self.assertEqual(response.headers.get('cache-control'), 'no-store')
        self.assertNotIn('parsed_numbers', response.json())
        self.assertNotIn('parsed_dates', response.json())

    def test_original_positive_and_hold(self):
        r = self.x(formulas={'C1': '=A1+B1'}, locale='tr-TR', numbers={'total': '12.345,67'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['parsed_numbers'], {'total': '12345.67'})
        self.assertEqual(r.json()['formula_graph'], {'C1': ['A1','B1']})
        self.assertEqual(r.json()['decision'], 'HOLD')
        self.assertIs(r.json()['release_allowed'], False)
        self.assertIs(r.json()['prod_commit_ratified'], False)
        self.assertEqual(r.headers['cache-control'], 'no-store')

    def test_exact_number_types(self):
        for value in (1.25, 1, True, None, [], {}):
            with self.subTest(value=value):
                self.reject(self.x(numbers={'total': value}))

    def test_container_types(self):
        for name in ('numbers','formulas','dates'):
            for val in ([], [1], 0, False, None, 'x'):
                with self.subTest(name=name,val=val):
                    self.reject(self.x(**{name:val}))

    def test_formula_exact_types(self):
        for val in (1, True, None, [], {}):
            with self.subTest(val=val):
                self.reject(self.x(formulas={'C1':val}))
        self.reject(self.x(formulas={'A1':'=B1','B1':'=A1'}),409)
        chain = {f'A{i}': f'=A{i+1}' for i in range(1, 1501)}
        self.reject(self.x(formulas=chain))

    def test_invalid_locale_even_empty(self):
        for loc in ('xx-ZZ', None, 12, True):
            with self.subTest(loc=loc):
                self.reject(self.x(locale=loc))

    def test_dates_existing_engine(self):
        r = self.x(dates={'day':'61','calendar':'13.12.2026'}, excel_date_epoch='1900')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['parsed_dates'],{'day':'1900-03-01','calendar':'2026-12-13'})
        self.assertEqual(r.json()['decision'],'HOLD')
        self.assertIs(r.json()['release_allowed'],False)
        r = self.x(locale='en-US', dates={'day':'0','calendar':'12/13/2026'},excel_date_epoch='1904')
        self.assertEqual(r.json()['parsed_dates'],{'day':'1904-01-01','calendar':'2026-12-13'})

    def test_invalid_date_or_epoch(self):
        for kw in ({'dates':{'day':'60'},'excel_date_epoch':'1900'}, {'dates':{'day':'61'}},
                   {'dates':{'day':61},'excel_date_epoch':'1900'}, {'dates':{'day':'31.02.2026'}},
                   {'dates':{'day':'61'},'excel_date_epoch':1900}, {'excel_date_epoch':'x'}):
            with self.subTest(kw=kw): self.reject(self.x(**kw))

    def test_ooxml_input_type(self):
        for val in (123, True, None, [], {}):
            with self.subTest(val=val): self.reject(self.x(ooxml_base64=val))

    def test_obligation_preserves_hold_and_dst(self):
        r = self.o(due_local_iso='2026-07-15T10:00:00',tz_name='Europe/Berlin')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['dst_offset_seconds'],3600)
        for k in ('release_allowed','spend_allowed','bid_allowed','external_effect_allowed'):
            self.assertIs(r.json()[k],False)
        for local, reason in (('2026-03-29T02:30:00','ERR_TIMEZONE_GAP'),('2026-10-25T02:30:00','ERR_TIMEZONE_FOLD_AMBIGUOUS')):
            r = self.o(due_local_iso=local,tz_name='Europe/Berlin')
            self.reject(r)
            self.assertEqual(r.json()['reason'],reason)

    def test_obligation_types_and_epoch_overflow(self):
        for local,zone in ((True,'UTC'),('2026-01-01T00:00',None),('0001-01-01T00:00:00','Asia/Tokyo'),('9999-12-31T23:59:59','America/New_York')):
            with self.subTest(local=local,zone=zone): self.reject(self.o(due_local_iso=local,tz_name=zone))

    def test_clock_forbidden(self):
        self.reject(self.x(now_epoch=100))
        self.reject(self.o(due_local_iso='2026-01-01T00:00',tz_name='UTC',now_epoch=100))

if __name__ == '__main__': unittest.main()
