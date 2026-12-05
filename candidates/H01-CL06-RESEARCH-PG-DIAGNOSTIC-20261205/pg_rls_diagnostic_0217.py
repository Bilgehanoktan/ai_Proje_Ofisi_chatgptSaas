"""0217 isolated two-tenant PostgreSQL diagnostic fixture, NOT product DDL.
No role/database creation, no external service, no real IAM or protected COMMIT.
Use three preprovisioned non-privileged login roles and a NEW disposable database.
"""
import argparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unittest

MANIFEST = '117b88ef661eabf30b3f731a1f28a7ff5d0911c6'
ACK = 'CL06_RLS_DISPOSABLE_LOCAL_ONLY'
PREFIX = 'aicos_d0_rls_'
SCHEMA = 'cl06_rls_fixture'
ROLE_NAMES = ('owner', 'a', 'b')
PINS = {
    'scripts/verify_product.py': 'dd414ebd0b65d8e9c3eec47fdeed03a00e5879e8',
    'scripts/run_pg_acceptance_0215.py': '7cde2a62eee46ce4e682451f82a1c6b3245cf94a',
    'docs/0217/PG_RLS_ACCEPTANCE.md': '1e7d7f9e773cffffb0cecfb0c9388ebe1da90f5a',
}
TABLES = ('head', 'event')


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def check_profiles(profiles, validate_info):
    if set(profiles) != set(ROLE_NAMES): raise ValueError('RLS_PROFILE_SET_HOLD')
    roles = {}; endpoints = set()
    for kind in ROLE_NAMES:
        info = profiles[kind]
        db, user = validate_info(info, PREFIX)
        roles[kind] = user
        endpoints.add((info['host'], int(info.get('port', '5432')), db))
    if len(endpoints) != 1 or len(set(roles.values())) != 3:
        raise ValueError('RLS_ROLE_OR_ENDPOINT_ALIAS_HOLD')
    return roles, next(iter(endpoints))


def diagnostic_connection_options(info):
    """Apply only after the original disposable DSN allowlist validates input."""
    return dict(info, hostaddr=info['host'], port=info.get('port', '5432'),
                sslmode='disable', gssencmode='disable',
                require_auth='scram-sha-256', channel_binding='disable',
                connect_timeout='3')


def sqlstate(exc):
    return getattr(exc, 'sqlstate', None)


def result_summary(result):
    ok = (result.wasSuccessful() and result.testsRun == 10 and not result.skipped
          and not result.expectedFailures and not result.unexpectedSuccesses)
    return dict(status='D0_RLS_FIXTURE_PASS' if ok else 'HOLD', ran=result.testsRun,
                failures=len(result.failures), errors=len(result.errors), skips=len(result.skipped),
                failed_methods=sorted({t.id().split('.')[-1] for t,_ in result.failures + result.errors}),
                expected_failures=len(result.expectedFailures), unexpected_successes=len(result.unexpectedSuccesses),
                product_rls='NOT_RUN', real_iam='HOLD', protected_commit='HOLD', independent_acceptance='HOLD')


def suite(pg, dsns, roles, endpoint):
    from psycopg import sql
    host, port, dbname = endpoint
    qschema = sql.Identifier(SCHEMA)
    server_identity = []
    def table(name): return sql.Identifier(SCHEMA, name)
    def connect(kind):
        db = pg.connect(dsns[kind], connect_timeout=3)
        try:
            r = db.execute('''SELECT current_database(),session_user,current_user,
                rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication,rolcanlogin,
                inet_server_addr()::text,inet_server_port(),pg_postmaster_start_time(),
                (SELECT oid FROM pg_database WHERE datname=current_database()),
                (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()),
                has_database_privilege(session_user,current_database(),'CREATE')
                FROM pg_roles WHERE rolname=session_user''').fetchone()
            # Client endpoint is loopback-pinned; Docker may translate the server address/port.
            if (not r or r[:9] != (dbname,roles[kind],roles[kind],False,False,False,False,False,True)
                    or not r[9] or not r[10] or r[13] != roles['owner']
                    or (kind != 'owner' and r[14])):
                raise PermissionError('RLS_ROLE_OR_SERVER_HOLD')
            if server_identity and tuple(r[9:13]) != server_identity[0]:
                raise PermissionError('RLS_DIFFERENT_SERVER_HOLD')
            if not server_identity: server_identity.append(tuple(r[9:13]))
            if db.execute('SHOW server_version_num').fetchone() != ('160016',):
                raise RuntimeError('RLS_SERVER_VERSION_HOLD')
            # Reject ANY role membership, not just direct membership in owner/peer.
            if db.execute('SELECT EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=session_user)').fetchone() != (False,):
                raise PermissionError('RLS_ROLE_MEMBERSHIP_HOLD')
            db.commit()
            db.execute("SET LOCAL search_path = pg_catalog")
            db.execute("SET LOCAL row_security = on")
            db.execute("SET LOCAL statement_timeout = '5s'")
            db.execute("SET LOCAL lock_timeout = '3s'")
            return db
        except BaseException:
            db.close(); raise

    @contextmanager
    def tx(kind):
        db=connect(kind)
        try: yield db
        finally:
            try: db.rollback()
            finally: db.close()

    class RLSFixture(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            owner=connect('owner'); cls.owner=owner
            cls.addClassCleanup(owner.close)
            if owner.execute('SELECT pg_try_advisory_lock(2170217)').fetchone() != (True,):
                raise RuntimeError('RLS_GUARD_BUSY')
            if owner.execute('SELECT to_regnamespace(%s) IS NULL',(SCHEMA,)).fetchone() != (True,):
                raise RuntimeError('RLS_SCHEMA_EXISTS_NO_TOUCH')
            owner.commit()
            owner.execute("SET statement_timeout='5s'")
            owner.execute("SET lock_timeout='3s'")
            owner.commit()
            # Check both runtime identities before any DDL, then recheck each connection.
            for kind in ('a','b'):
                with tx(kind): pass
            # Exact fixture schema only. DDL/GRANT atomic; never touch product schema.
            with owner.transaction():
                owner.execute(sql.SQL('CREATE SCHEMA {}').format(qschema))
                owner.execute(sql.SQL('REVOKE ALL ON SCHEMA {} FROM PUBLIC').format(qschema))
                owner.execute(sql.SQL('CREATE TABLE {} (tenant text NOT NULL, id text NOT NULL, value text NOT NULL, PRIMARY KEY(tenant,id))').format(table('head')))
                owner.execute(sql.SQL('CREATE TABLE {} (tenant text NOT NULL, id text NOT NULL, head_id text NOT NULL, PRIMARY KEY(tenant,id), FOREIGN KEY(tenant,head_id) REFERENCES {}(tenant,id))').format(table('event'),table('head')))
                for name in TABLES:
                    t=table(name)
                    owner.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(t))
                    owner.execute(sql.SQL('ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(t))
                    owner.execute(sql.SQL('REVOKE ALL ON {} FROM PUBLIC').format(t))
                    for kind in ('a','b'):
                        role=sql.Identifier(roles[kind]); tenant=sql.Literal('tenant-'+kind)
                        # session_user is authenticated login, not a caller-settable GUC.
                        pred=sql.SQL('(session_user = {} AND tenant = {})').format(sql.Literal(roles[kind]),tenant)
                        owner.execute(sql.SQL('CREATE POLICY {} ON {} FOR ALL TO {} USING ({}) WITH CHECK ({})').format(sql.Identifier('tenant_'+kind),t,role,pred,pred))
                        owner.execute(sql.SQL('GRANT SELECT, INSERT, UPDATE, DELETE ON {} TO {}').format(t,role))
                for kind in ('a','b'):
                    owner.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(qschema,sql.Identifier(roles[kind])))
            cls.addClassCleanup(cls.cleanup_schema)
            for kind in ('a','b'):
                with tx(kind) as db:
                    db.execute(sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),('tenant-'+kind,'same','seed-'+kind))
                    db.execute(sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('event')),('tenant-'+kind,'event','same'))
                    if kind=='b': db.execute(sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),('tenant-b','only-b','v'))
                    db.commit()

        @classmethod
        def cleanup_schema(cls):
            # Only schema successfully created above; no role/DB deletion.
            cls.owner.rollback()
            with cls.owner.transaction():
                for name in ('event','head'):
                    cls.owner.execute(sql.SQL('DROP TABLE {}').format(table(name)))
                cls.owner.execute(sql.SQL('DROP SCHEMA {}').format(qschema))

        def denied(self, db, query, params=(), expected='42501'):
            with self.assertRaises(pg.Error) as caught:
                # Savepoint keeps surrounding diagnostic transaction usable.
                with db.transaction(): db.execute(query,params)
            self.assertEqual(sqlstate(caught.exception),expected)

        def test_policy_inventory(self):
            with tx('owner') as db:
                rows=db.execute('''SELECT relname,relrowsecurity,relforcerowsecurity
                    FROM pg_class JOIN pg_namespace n ON n.oid=relnamespace
                    WHERE n.nspname=%s AND relkind='r' ORDER BY relname''',(SCHEMA,)).fetchall()
                self.assertEqual(rows,[('event',True,True),('head',True,True)])
                rows=db.execute('SELECT tablename,policyname,cmd,roles::text,qual,with_check FROM pg_policies WHERE schemaname=%s ORDER BY tablename,policyname',(SCHEMA,)).fetchall()
                self.assertEqual([(t,p,c) for t,p,c,*_ in rows],[(t,'tenant_'+k,'ALL') for t in sorted(TABLES) for k in ('a','b')])
                self.assertTrue(all('session_user' in q.lower() and 'session_user' in w.lower() for *_,q,w in rows))

        def test_same_tenant_crud(self):
            for k in ('a','b'):
                with tx(k) as db:
                    t='tenant-'+k
                    db.execute(sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),(t,'new','v'))
                    self.assertEqual(db.execute(sql.SQL('UPDATE {} SET value=%s WHERE id=%s RETURNING tenant,value').format(table('head')),('v2','new')).fetchall(),[(t,'v2')])
                    self.assertEqual(db.execute(sql.SQL('DELETE FROM {} WHERE id=%s RETURNING tenant').format(table('head')),('new',)).fetchall(),[(t,)])

        def test_cross_tenant_select_join(self):
            for k in ('a','b'):
                with tx(k) as db:
                    t='tenant-'+k
                    self.assertCountEqual(db.execute(sql.SQL('SELECT tenant,id FROM {}').format(table('head'))).fetchall(),[(t,'same')]+([(t,'only-b')] if k=='b' else []))
                    self.assertEqual(db.execute(sql.SQL('SELECT h.tenant,e.tenant FROM {} h JOIN {} e ON h.tenant=e.tenant AND h.id=e.head_id').format(table('head'),table('event'))).fetchall(),[(t,t)])

        def test_cross_tenant_insert_update_delete(self):
            for k,other in (('a','b'),('b','a')):
                with tx(k) as db:
                    t='tenant-'+other
                    self.denied(db,sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),(t,'bad','v'))
                    self.denied(db,sql.SQL('UPDATE {} SET tenant=%s WHERE id=%s').format(table('head')),(t,'same'))
                    self.assertEqual(db.execute(sql.SQL('UPDATE {} SET value=%s WHERE tenant=%s').format(table('head')),('bad',t)).rowcount,0)
                    self.assertEqual(db.execute(sql.SQL('DELETE FROM {} WHERE tenant=%s').format(table('event')),(t,)).rowcount,0)

        def test_forged_context(self):
            with tx('a') as db:
                db.execute("SELECT set_config('aicos.tenant','tenant-b',true)")
                self.assertEqual(db.execute(sql.SQL('SELECT tenant FROM {}').format(table('head'))).fetchall(),[('tenant-a',)])
                self.denied(db,sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),('tenant-b','fake','v'))

        def test_role_escalation(self):
            with tx('a') as db:
                for k in ('owner','b'):
                    self.denied(db,sql.SQL('SET ROLE {}').format(sql.Identifier(roles[k])))
                self.denied(db,sql.SQL('ALTER TABLE {} DISABLE ROW LEVEL SECURITY').format(table('head')))
                self.denied(db,sql.SQL('TRUNCATE {}').format(table('event')))
                db.execute("SET LOCAL row_security = off")
                self.denied(db,sql.SQL('SELECT * FROM {}').format(table('head')))

        def test_owner_force_missing_context(self):
            with tx('owner') as db:
                self.assertEqual(db.execute(sql.SQL('SELECT * FROM {}').format(table('head'))).fetchall(),[])
                self.denied(db,sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),('tenant-a','bad','v'))
                # FORCE RLS does not protect against an adversarial DDL owner.

        def test_foreign_key_isolation(self):
            with tx('b') as db:
                self.denied(db,sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('event')),('tenant-a','bad','only-b'))
            with tx('a') as db:
                self.denied(db,sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('event')),('tenant-a','missing','only-b'),expected='23503')

        def test_concurrent_distinct_tenant_rows(self):
            barrier=Barrier(2,timeout=5)
            def writer(k):
                with tx(k) as db:
                    barrier.wait()
                    rows=db.execute(sql.SQL('UPDATE {} SET value=%s WHERE id=%s RETURNING tenant').format(table('head')),('parallel','same')).fetchall()
                    barrier.wait()
                    return rows
            with ThreadPoolExecutor(max_workers=2) as workers:
                results=list(workers.map(writer,('a','b')))
            self.assertEqual(results,[[('tenant-a',)],[('tenant-b',)]])

        def test_rollback_and_fresh_connection(self):
            with tx('a') as db:
                db.execute(sql.SQL('INSERT INTO {} VALUES (%s,%s,%s)').format(table('head')),('tenant-a','rollback','v'))
                db.execute("SELECT set_config('aicos.tenant','tenant-b',true)")
            with tx('a') as db:
                self.assertEqual(db.execute(sql.SQL('SELECT id FROM {}').format(table('head'))).fetchall(),[('same',)])
                self.assertIn(db.execute("SELECT current_setting('aicos.tenant',true)").fetchone()[0],(None,''))
            with tx('b') as db:
                self.assertEqual(db.execute(sql.SQL('SELECT DISTINCT tenant FROM {}').format(table('head'))).fetchall(),[('tenant-b',)])
    return unittest.defaultTestLoader.loadTestsFromTestCase(RLSFixture)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',required=True,type=Path); ap.add_argument('--execute',action='store_true')
    a=ap.parse_args(); root=a.root.resolve()
    if not a.execute or os.environ.get('AICOS_CL06_RLS_ACK')!=ACK:
        print('HOLD: explicit disposable local RLS opt-in required'); return 2
    if not sys.flags.isolated or not sys.dont_write_bytecode: raise ValueError('RLS_ISOLATED_PYTHON_REQUIRED')
    for name,pin in PINS.items():
        p=root/name
        if p.resolve()!=p or git_blob(p.read_bytes())!=pin: raise ValueError('RLS_SOURCE_PIN_HOLD')
    sys.path.insert(0,str(root/'scripts'))
    from verify_product import verify
    from run_pg_acceptance_0215 import validate_info
    verify(root,MANIFEST)
    raw={k:os.environ.pop('AICOS_CL06_RLS_'+k.upper()+'_DSN','') for k in ROLE_NAMES}
    for k in tuple(os.environ):
        if k.upper().startswith('PG'): del os.environ[k]
    os.environ.update(PGPASSFILE=os.devnull,PGSERVICEFILE=os.devnull,PGSSLMODE='disable',PSYCOPG_IMPL='python')
    import psycopg
    from psycopg.conninfo import conninfo_to_dict,make_conninfo
    if sys.version_info[:3]!=(3,13,17) or psycopg.__version__!='3.3.9' or psycopg.pq.__impl__!='python' or psycopg.pq.version()!=180007:
        raise ValueError('RLS_RUNTIME_PIN_HOLD')
    profiles={k:conninfo_to_dict(v) for k,v in raw.items()}; roles,endpoint=check_profiles(profiles,validate_info)
    dsns={k:make_conninfo(**diagnostic_connection_options(v)) for k,v in profiles.items()}
    with open(os.devnull,'w') as stream: result=unittest.TextTestRunner(stream=stream,verbosity=0).run(suite(psycopg,dsns,roles,endpoint))
    report=result_summary(result); print(json.dumps(report));return 0 if report['status']=='D0_RLS_FIXTURE_PASS' else 1


if __name__=='__main__':
    try:sys.exit(main())
    except Exception:print('HOLD: RLS preflight failed; inspect local environment without sharing credentials');sys.exit(1)
