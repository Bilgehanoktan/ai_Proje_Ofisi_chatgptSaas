"""Catalog cursor-double regressions; not a physical PostgreSQL acceptance test."""
import importlib
import os
import unittest

rls = importlib.import_module(os.environ.get('RLS_AUDIT_MODULE', 'app.core.transaction.postgres_product_rls'))
SCHEMA = 'worktype_obl_candidate'
TABLE = 'obligations'
POLICY = 'product_rls_' + TABLE
PREDICATE = '(' + ' AND '.join(
    f"({field} = NULLIF(current_setting('app.{field}'::text, true), ''::text))"
    for field in ('tenant_id', 'company_id', 'environment_id')
) + ')'
ROLE = ('app', 'app', False, False, False, False)


def policy(name=POLICY, cmd='ALL', qual=PREDICATE, check=PREDICATE, permissive='PERMISSIVE', roles='{public}'):
    return (name, cmd, qual, check, permissive, roles)


class CatalogCursor:
    def __init__(self, policies=None, role=ROLE, table=(True, True)):
        self.policies = [policy()] if policies is None else policies
        self.role = role
        self.table = table
        self.rows = []

    def execute(self, sql, args=()):
        if 'FROM pg_class' in sql:
            self.rows = [] if self.table is None else [self.table]
        elif 'FROM pg_policies' in sql:
            # Model the original name filter as well as the new complete-set query.
            self.rows = [r for r in self.policies if len(args) != 3 or r[0] == args[2]]
        elif 'FROM pg_roles' in sql:
            self.rows = [] if self.role is None else [self.role]
        else:
            raise AssertionError(sql)

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows


class ProductRlsCatalogAudit(unittest.TestCase):
    def audit(self, **kwargs):
        return rls.verify_product_rls_catalog(CatalogCursor(**kwargs), schemas=(SCHEMA,))

    def reject(self, **kwargs):
        self.assertFalse(self.audit(**kwargs)['ok'])

    def test_expected_policy_and_role(self):
        self.assertTrue(self.audit()['ok'])

    def test_true_using(self):
        self.reject(policies=[policy(qual='true')])

    def test_true_with_check(self):
        self.reject(policies=[policy(check='true')])

    def test_missing_with_check(self):
        self.reject(policies=[policy(check=None)])

    def test_cross_scope_or(self):
        self.reject(policies=[policy(qual=PREDICATE.replace(' AND ', ' OR ', 1))])

    def test_wrong_setting(self):
        self.reject(policies=[policy(check=PREDICATE.replace('app.company_id', 'app.tenant_id'))])

    def test_cast_inside_literal(self):
        self.reject(policies=[policy(qual=PREDICATE.replace('app.company_id', 'app.company_id::text'))])

    def test_extra_permissive_policy(self):
        self.reject(policies=[policy(), policy(name='allow_all', qual='true', check='true')])

    def test_extra_restrictive_policy(self):
        self.reject(policies=[policy(), policy(name='unexpected', permissive='RESTRICTIVE')])

    def test_wrong_role_set(self):
        self.reject(policies=[policy(roles='{app}')])

    def test_wrong_permissive_mode(self):
        self.reject(policies=[policy(permissive='RESTRICTIVE')])

    def test_wrong_command(self):
        self.reject(policies=[policy(cmd='SELECT')])

    def test_missing_policy(self):
        self.reject(policies=[])

    def test_current_superuser(self):
        self.reject(role=('app', 'app', True, False, False, False))

    def test_current_bypassrls(self):
        self.reject(role=('app', 'app', False, True, False, False))

    def test_session_superuser(self):
        self.reject(role=('app', 'admin', False, False, True, False))

    def test_session_bypassrls(self):
        self.reject(role=('app', 'admin', False, False, False, True))

    def test_missing_role(self):
        self.reject(role=None)

    def test_force_disabled(self):
        self.reject(table=(True, False))

    def test_rls_disabled(self):
        self.reject(table=(False, True))

    def test_missing_table(self):
        self.reject(table=None)

    def test_empty_scope_rejected(self):
        with self.assertRaises(ValueError):
            rls.verify_product_rls_catalog(CatalogCursor(), schemas=())

    def test_duplicate_scope_rejected(self):
        with self.assertRaises(ValueError):
            rls.verify_product_rls_catalog(CatalogCursor(), schemas=(SCHEMA, SCHEMA))

    def test_catalog_preserved(self):
        self.assertEqual(len(rls.PRODUCT_RLS_CATALOG), 7)
        self.assertEqual(sum(map(len, rls.PRODUCT_RLS_CATALOG.values())), 36)


if __name__ == '__main__':
    unittest.main(verbosity=2)
