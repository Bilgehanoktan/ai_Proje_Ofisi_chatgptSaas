"""Offline source-profile checks; no PostgreSQL or psycopg import or connection."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent
NAMES = ('pg_rls_diagnostic_0217.py', 'pg_research_company_diagnostic.py')


def load_profile(name):
    tree = ast.parse((ROOT / name).read_text(encoding='utf-8'))
    helper = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                  and node.name == 'diagnostic_connection_options')
    scope = {}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), name, 'exec'), scope)
    return scope[helper.name], tree


class DiagnosticAuthProfile(unittest.TestCase):
    def test_explicit_protocol_and_auth_constraints(self):
        for name in NAMES:
            with self.subTest(name=name):
                profile, _ = load_profile(name)
                original = dict(host='127.0.0.1', dbname='aicos_d0_fixture', user='fixture')
                got = profile(original)
                self.assertEqual(got, dict(original, hostaddr='127.0.0.1', port='5432',
                                          sslmode='disable', gssencmode='disable',
                                          require_auth='scram-sha-256', channel_binding='disable',
                                          connect_timeout='3'))
                self.assertNotIn('hostaddr', original)

    def test_ipv6_and_explicit_port(self):
        for name in NAMES:
            with self.subTest(name=name):
                profile, _ = load_profile(name)
                got = profile(dict(host='::1', port='55432', user='fixture', dbname='fixture'))
                self.assertEqual((got['hostaddr'], got['port']), ('::1', '55432'))

    def test_each_main_uses_profile_for_conninfo(self):
        for name in NAMES:
            with self.subTest(name=name):
                _, tree = load_profile(name)
                main = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                            and node.name == 'main')
                calls = [n for n in ast.walk(main) if isinstance(n, ast.Call)
                         and isinstance(n.func, ast.Name) and n.func.id == 'make_conninfo']
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(calls[0].keywords), 1)
                kw = calls[0].keywords[0]
                self.assertIsNone(kw.arg)
                self.assertIsInstance(kw.value, ast.Call)
                self.assertEqual(kw.value.func.id, 'diagnostic_connection_options')


if __name__ == '__main__':
    unittest.main()
