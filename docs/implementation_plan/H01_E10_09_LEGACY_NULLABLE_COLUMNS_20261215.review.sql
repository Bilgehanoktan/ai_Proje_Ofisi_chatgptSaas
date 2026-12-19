-- REVIEW ONLY: E10-09, for approved disposable PostgreSQL DEV.
-- Base: candidate 66321ba3acb04a9a9a7be9257ffe7af23a4839f4.
-- Run ONLY after exact schema/role review. This is NOT a legacy data migration,
-- a deployment script, a billing authority, or permission to change a real DB.
-- Legacy values may be depleted balances: never infer cap or initialize usage.
BEGIN;
LOCK TABLE platform_ops_candidate.subscriptions IN ACCESS EXCLUSIVE MODE;
-- Abort rather than attempt an unreviewed migration on a different schema.
DO $preflight$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'platform_ops_candidate' AND c.relname = 'subscriptions'
          AND c.relkind = 'r' AND c.relrowsecurity AND c.relforcerowsecurity
    ) THEN
        RAISE EXCEPTION 'E10_09_EXPECTED_RLS_SCHEMA_HOLD';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'platform_ops_candidate' AND table_name = 'subscriptions'
          AND column_name = 'max_monthly_micro_usd' AND data_type = 'bigint'
          AND is_nullable = 'NO'
    ) OR EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'platform_ops_candidate' AND table_name = 'subscriptions'
          AND column_name IN ('quota_period_start', 'monthly_consumed_micro_usd')
    ) THEN
        RAISE EXCEPTION 'E10_09_UNEXPECTED_SCHEMA_HOLD';
    END IF;
END;
$preflight$;
ALTER TABLE platform_ops_candidate.subscriptions
    ADD COLUMN quota_period_start DATE,
    ADD COLUMN monthly_consumed_micro_usd BIGINT,
    ADD CONSTRAINT subscriptions_monthly_quota_state_ck CHECK (
        (quota_period_start IS NULL AND monthly_consumed_micro_usd IS NULL)
        OR (quota_period_start IS NOT NULL AND monthly_consumed_micro_usd IS NOT NULL
            AND EXTRACT(DAY FROM quota_period_start) = 1
            AND monthly_consumed_micro_usd BETWEEN 0 AND max_monthly_micro_usd)
    );
-- All preexisting rows retain the exact legacy amount and two NULL fields.
-- Existing consumer MUST NOT run against the migrated schema.
-- No UPDATE, no backfill, no authority change, no removal of RLS.
-- Deliberately roll back this review script; a separately authorized, versioned
-- migration must be coupled to reconciled cap/usage, period history, the new
-- consumer, idempotency and physical concurrency tests before being committed.
ROLLBACK;
