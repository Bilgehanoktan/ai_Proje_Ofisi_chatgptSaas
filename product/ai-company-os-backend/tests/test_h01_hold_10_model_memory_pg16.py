"""Hold Closure 10 — Physical PG 16.16 Model Router/Fallback (E04-09) & Memory Context Isolation (E04-10).

Zero test-fixture RLS SQL; covers RT-023 (approved fallback only, no unauthorized provider/spend)
and RT-027/028/029 (authorized scope snapshot, deterministic model input digest, cross-tenant 0-row deny).
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
import unittest

import psycopg

from app.api import postgres_e05_e08_projection_qa_service as qa_svc
from app.core.agent_runtime.lifecycle import Scope
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.engines.model_gateway.capability_resolver import CapabilityQuery
from app.engines.model_gateway.cost_estimator import CostProfile
from app.engines.model_gateway.profile_registry import (
    ModelProfile,
    catalog_digest,
    profile_digest,
)
from app.engines.model_gateway.provider_contract import ProviderKind
from app.engines.model_gateway.registry import AdapterPin
from app.engines.model_gateway.router import (
    RouteMetric,
    RoutePolicy,
    inspect_route,
    metrics_digest,
    policy_digest,
)

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


def _set_scope(cur, scope: T03Scope) -> None:
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cur.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cur.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestHold10ModelRouterAndMemoryContextPG16(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aios_rls_app') THEN
                            CREATE ROLE aios_rls_app LOGIN PASSWORD 'aios_rls_pw'
                                NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                        END IF;
                    END$$;
                    """
                )
                cur.execute("DROP SCHEMA IF EXISTS qa_skill_candidate CASCADE")
                cur.execute(qa_svc.E05_E08_QA_SKILL_DDL)
                cur.execute("GRANT USAGE ON SCHEMA qa_skill_candidate TO aios_rls_app")
                cur.execute(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA qa_skill_candidate TO aios_rls_app"
                )
        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a = T03Scope("tenant-mm-a", "comp-mm-a", "d0")
        cls.scope_b = T03Scope("tenant-mm-b", "comp-mm-b", "d0")

    def test_01_e04_09_router_pin_fallback_and_unauthorized_provider_or_epoch_deny(self) -> None:
        """E04-09 (RT-023): Only pinned SAMPLE candidates eligible; stale epoch/pin & external provider denied."""
        s = Scope(
            "synthetic-tenant",
            "synthetic-company",
            "A0_SAMPLE_ONLY",
            "sha256:" + "a" * 64,
            "task",
            "demo-run",
            "demo-agent",
            "demo-principal",
        )
        pin_sample = AdapterPin(s, "demo-model", "v1", "b" * 64, ("text",), ())
        pin_ext = replace(pin_sample, adapter_id="external-blocked")
        reg = (pin_sample, pin_ext)
        p_sample = ModelProfile(
            pin_sample,
            ProviderKind.SAMPLE,
            "sample-research-v1",
            "v1",
            1000,
            200,
            ("synthetic",),
            ("local",),
            ("routine",),
            "cost-a",
            "latency-a",
        )
        non_sample_kind = next(k for k in ProviderKind if k is not ProviderKind.SAMPLE)
        p_ext = replace(
            p_sample,
            adapter=pin_ext,
            provider=non_sample_kind,
            model_id="ext-blocked-v1",
            cost_profile_ref="cost-b",
            latency_profile_ref="latency-b",
        )
        profiles = (p_sample, p_ext)
        d_sample = profile_digest(p_sample, reg)
        d_ext = profile_digest(p_ext, reg)
        cat_pin = catalog_digest(profiles, reg, s)

        c_sample = CostProfile(d_sample, "cost-a", "USD", 100, 10, 20, 1)
        c_ext = replace(c_sample, profile_digest=d_ext, reference="cost-b")
        metrics = (
            RouteMetric(d_sample, c_sample, "latency-a", 40),
            RouteMetric(d_ext, c_ext, "latency-b", 40),
        )
        m_pin = metrics_digest(metrics)
        policy = RoutePolicy(
            s, "policy-v1", cat_pin, (d_sample, d_ext), m_pin, "USD", 500, 100, 2, 3
        )
        p_pin = policy_digest(policy)
        query = CapabilityQuery(s, ("text",), "synthetic", "local", "routine", 40, 10)

        # 1) Valid pinned screening: SAMPLE eligible, non-SAMPLE excluded with PROVIDER_EGRESS_HOLD, spend_allowed=False
        rev = inspect_route(query, profiles, reg, policy, p_pin, metrics, 2, 3)
        self.assertEqual(rev.decision, "HOLD")
        self.assertFalse(rev.spend_allowed)
        self.assertFalse(rev.provider_call_allowed)
        self.assertEqual([c.profile_digest for c in rev.candidates], [d_sample])
        self.assertIn((d_ext, "PROVIDER_EGRESS_HOLD"), rev.excluded)

        # 2) Revoked / drifted policy epoch denied fail-closed
        rev_stale = inspect_route(query, profiles, reg, policy, p_pin, metrics, 3, 3)
        self.assertEqual(rev_stale.reason, "ROUTE_SCOPE_EPOCH_HOLD")
        self.assertEqual(rev_stale.candidates, ())

        # 3) Tampered policy pin denied fail-closed
        rev_bad_pin = inspect_route(query, profiles, reg, policy, "0" * 64, metrics, 2, 3)
        self.assertEqual(rev_bad_pin.reason, "ROUTE_POLICY_PIN_HOLD")
        self.assertEqual(rev_bad_pin.candidates, ())

    def test_02_e04_10_memory_context_snapshot_digest_and_cross_tenant_rls_isolation(self) -> None:
        """E04-10 (RT-027/028/029): Authorized scope snapshot + deterministic model input digest + cross-tenant 0-row."""
        snapshot_payload = {
            "scope": [self.scope_a.tenant_id, self.scope_a.company_id, self.scope_a.environment_id],
            "workitem_id": "wi-mm-10",
            "records": [{"id": "mem-1", "kind": "VERIFIED_FACT"}],
        }
        mem_digest = "sha256:" + hashlib.sha256(
            json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        pol_digest = "sha256:" + "5" * 64

        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                res = qa_svc.record_skill_memory_binding(
                    cur,
                    scope=self.scope_a,
                    workitem_id="wi-mm-10",
                    run_id="run-mm-10",
                    skill_ref="skill-research-v1",
                    policy_digest=pol_digest,
                    memory_snapshot_digest=mem_digest,
                )
                self.assertFalse(res["retrieval_allowed"])
                self.assertEqual(res["decision"], "HOLD")
            conn.commit()

        # Tenant A reads its own binding with exact snapshot digest
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_a)
                cur.execute(
                    "SELECT memory_snapshot_digest, retrieval_allowed FROM qa_skill_candidate.skill_memory_bindings "
                    "WHERE workitem_id = 'wi-mm-10'"
                )
                row = cur.fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row[0], mem_digest)
                self.assertFalse(row[1])

        # Tenant B sees 0 rows (no cross-tenant memory context leakage)
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                _set_scope(cur, self.scope_b)
                cur.execute("SELECT count(*) FROM qa_skill_candidate.skill_memory_bindings")
                self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
