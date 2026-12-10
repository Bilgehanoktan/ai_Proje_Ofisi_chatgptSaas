-- T03 Physical A1 Data Model (Isolated DEV Candidate for PostgreSQL 16.16)
-- Implements H01-MVP03-PHYSICAL-A1 five-relation direction:
--   1. project_heads
--   2. project_revisions (immutable)
--   3. worktype_versions (immutable)
--   4. worktype_scope_bindings
--   5. workitem_heads (HUMAN_WORKITEM_REQUEST, strictly separate from AgentRun)
-- Includes ENABLE + FORCE ROW LEVEL SECURITY on all 5 tables.
-- NOT a production migration; subject to H01/MI-10 final ratification.

CREATE SCHEMA IF NOT EXISTS t03_a1_candidate;

-- 1. Project Heads
CREATE TABLE t03_a1_candidate.project_heads (
    tenant_id          TEXT NOT NULL,
    company_id         TEXT NOT NULL,
    environment_id     TEXT NOT NULL,
    project_id         TEXT NOT NULL,
    current_revision   INTEGER NOT NULL CHECK (current_revision >= 1),
    owner_principal_id TEXT NOT NULL,
    workowner_ref      TEXT NOT NULL CHECK (length(trim(workowner_ref)) > 0),
    status             TEXT NOT NULL CHECK (status IN ('ACTIVE', 'ARCHIVED', 'HOLD')),
    version            INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id)
);

-- 2. Project Revisions (Immutable)
CREATE TABLE t03_a1_candidate.project_revisions (
    tenant_id           TEXT NOT NULL,
    company_id          TEXT NOT NULL,
    environment_id      TEXT NOT NULL,
    project_id          TEXT NOT NULL,
    revision_no         INTEGER NOT NULL CHECK (revision_no >= 1),
    revision_ref        TEXT NOT NULL CHECK (revision_ref ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    parent_revision_no  INTEGER NULL,
    content_digest      TEXT NOT NULL CHECK (content_digest ~ '^sha256:[a-f0-9]{64}$'),
    author_principal_id TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, revision_no),
    UNIQUE (tenant_id, company_id, environment_id, project_id, revision_ref),
    UNIQUE (tenant_id, company_id, environment_id, project_id, revision_no, revision_ref),
    CHECK (
        (revision_no = 1 AND parent_revision_no IS NULL) OR
        (revision_no > 1 AND parent_revision_no IS NOT NULL AND parent_revision_no = revision_no - 1)
    ),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id)
        REFERENCES t03_a1_candidate.project_heads (tenant_id, company_id, environment_id, project_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, parent_revision_no)
        REFERENCES t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no)
        ON DELETE RESTRICT
);

-- Link project_heads.current_revision to an existing project_revisions row (deferred for atomic head+rev1 creation)
ALTER TABLE t03_a1_candidate.project_heads
    ADD CONSTRAINT fk_project_heads_current_revision
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, current_revision)
    REFERENCES t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no)
    ON DELETE RESTRICT
    DEFERRABLE INITIALLY DEFERRED;

-- 3. WorkType Versions (Immutable, platform-scoped publication)
CREATE TABLE t03_a1_candidate.worktype_versions (
    worktype_id          TEXT NOT NULL,
    worktype_version     TEXT NOT NULL,
    plan_digest          TEXT NOT NULL CHECK (plan_digest ~ '^sha256:[a-f0-9]{64}$'),
    content_digest       TEXT NOT NULL CHECK (content_digest ~ '^sha256:[a-f0-9]{64}$'),
    provenance_digest    TEXT NOT NULL CHECK (provenance_digest ~ '^sha256:[a-f0-9]{64}$'),
    publish_ref          TEXT NOT NULL CHECK (length(trim(publish_ref)) > 0),
    publication_owner_id TEXT NOT NULL,
    status               TEXT NOT NULL CHECK (status IN ('PUBLISHED', 'DEPRECATED')),
    published_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (worktype_id, worktype_version),
    UNIQUE (worktype_id, worktype_version, content_digest, publish_ref)
);

-- 4. WorkType Scope Bindings (Per-scope revisioned activation of an immutable WorkTypeVersion;
--    historical revisions are preserved while at most ONE revision is active/current per scope+worktype+version)
CREATE TABLE t03_a1_candidate.worktype_scope_bindings (
    tenant_id        TEXT NOT NULL,
    company_id       TEXT NOT NULL,
    environment_id   TEXT NOT NULL,
    project_id       TEXT NOT NULL,
    worktype_id      TEXT NOT NULL,
    worktype_version TEXT NOT NULL,
    content_digest   TEXT NOT NULL CHECK (content_digest ~ '^sha256:[a-f0-9]{64}$'),
    binding_revision TEXT NOT NULL CHECK (length(trim(binding_revision)) > 0),
    binding_digest   TEXT NOT NULL CHECK (binding_digest ~ '^sha256:[a-f0-9]{64}$'),
    publish_ref      TEXT NOT NULL CHECK (length(trim(publish_ref)) > 0),
    entitlement_ref  TEXT NOT NULL CHECK (length(trim(entitlement_ref)) > 0),
    activation_ref   TEXT NULL CHECK (activation_ref IS NULL OR length(trim(activation_ref)) > 0),
    active           BOOLEAN NOT NULL DEFAULT TRUE,
    bound_by         TEXT NOT NULL,
    bound_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_revision),
    UNIQUE (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_revision, publish_ref, entitlement_ref),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id)
        REFERENCES t03_a1_candidate.project_heads (tenant_id, company_id, environment_id, project_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (worktype_id, worktype_version, content_digest, publish_ref)
        REFERENCES t03_a1_candidate.worktype_versions (worktype_id, worktype_version, content_digest, publish_ref)
        ON DELETE RESTRICT
);

-- Enforce at most ONE active/current ScopeBinding revision per (scope, project, worktype_id, worktype_version)
CREATE UNIQUE INDEX uq_worktype_scope_bindings_single_active
    ON t03_a1_candidate.worktype_scope_bindings (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version)
    WHERE active IS TRUE;

-- 5. WorkItem Heads (HUMAN_WORKITEM_REQUEST, strictly separate from AgentRun)
CREATE TABLE t03_a1_candidate.workitem_heads (
    tenant_id              TEXT NOT NULL,
    company_id             TEXT NOT NULL,
    environment_id         TEXT NOT NULL,
    project_id             TEXT NOT NULL,
    workitem_id            TEXT NOT NULL,
    project_revision_no    INTEGER NOT NULL,
    project_revision_ref   TEXT NOT NULL CHECK (project_revision_ref ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    worktype_id            TEXT NOT NULL,
    worktype_version       TEXT NOT NULL,
    binding_revision       TEXT NOT NULL CHECK (length(trim(binding_revision)) > 0),
    publish_ref            TEXT NOT NULL CHECK (length(trim(publish_ref)) > 0),
    entitlement_ref        TEXT NOT NULL CHECK (length(trim(entitlement_ref)) > 0),
    issuer_ref             TEXT NOT NULL CHECK (length(trim(issuer_ref)) > 0),
    authz_revision         TEXT NOT NULL CHECK (length(trim(authz_revision)) > 0),
    policy_epoch           INTEGER NOT NULL CHECK (policy_epoch >= 0),
    witness_epoch          INTEGER NOT NULL CHECK (witness_epoch >= 0),
    plan_ref               TEXT NOT NULL CHECK (length(trim(plan_ref)) > 0),
    plan_revision          TEXT NOT NULL CHECK (plan_revision ~ '^sha256:[a-f0-9]{64}$'),
    workowner_ref          TEXT NOT NULL CHECK (length(trim(workowner_ref)) > 0),
    request_kind           TEXT NOT NULL CHECK (request_kind = 'HUMAN_WORKITEM_REQUEST'),
    mutation_kind          TEXT NOT NULL CHECK (mutation_kind = 'T1_PROTECTED_MUTATION'),
    creation_anchor        TEXT NOT NULL CHECK (creation_anchor ~ '^sha256:[a-f0-9]{64}$'),
    request_digest         TEXT NOT NULL CHECK (request_digest ~ '^sha256:[a-f0-9]{64}$'),
    idempotency_key        TEXT NOT NULL CHECK (length(trim(idempotency_key)) > 0),
    requester_principal_id TEXT NOT NULL,
    iam_session_id         TEXT NOT NULL,
    org_membership_digest  TEXT NOT NULL CHECK (org_membership_digest ~ '^sha256:[a-f0-9]{64}$'),
    state                  TEXT NOT NULL CHECK (state IN ('CREATED', 'ADMITTED', 'RUNNING', 'COMPLETED', 'FAILED', 'HOLD')),
    version                INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, workitem_id),
    UNIQUE (tenant_id, company_id, environment_id, idempotency_key),
    UNIQUE (tenant_id, company_id, environment_id, project_id, workitem_id, idempotency_key, request_digest),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, project_revision_no, project_revision_ref)
        REFERENCES t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no, revision_ref)
        ON DELETE RESTRICT,
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_revision, publish_ref, entitlement_ref)
        REFERENCES t03_a1_candidate.worktype_scope_bindings (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_revision, publish_ref, entitlement_ref)
        ON DELETE RESTRICT
);

-- Immutability trigger for project_revisions and worktype_versions
CREATE OR REPLACE FUNCTION t03_a1_candidate.reject_immutable_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'IMMUTABLE_RECORD_VIOLATION: %.% cannot be %', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_project_revisions_immutable
    BEFORE UPDATE OR DELETE ON t03_a1_candidate.project_revisions
    FOR EACH ROW EXECUTE FUNCTION t03_a1_candidate.reject_immutable_mutation();

CREATE TRIGGER trg_worktype_versions_immutable
    BEFORE UPDATE OR DELETE ON t03_a1_candidate.worktype_versions
    FOR EACH ROW EXECUTE FUNCTION t03_a1_candidate.reject_immutable_mutation();

-- Preserve historical ScopeBinding revisions: forbid DELETE and forbid mutating any column
-- except active=TRUE -> FALSE supersession.
CREATE OR REPLACE FUNCTION t03_a1_candidate.protect_scope_binding_history()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'IMMUTABLE_SCOPE_BINDING_HISTORY_VIOLATION: DELETE forbidden on %.%', TG_TABLE_SCHEMA, TG_TABLE_NAME
            USING ERRCODE = '55000';
    END IF;
    IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.company_id IS DISTINCT FROM OLD.company_id
       OR NEW.environment_id IS DISTINCT FROM OLD.environment_id
       OR NEW.project_id IS DISTINCT FROM OLD.project_id
       OR NEW.worktype_id IS DISTINCT FROM OLD.worktype_id
       OR NEW.worktype_version IS DISTINCT FROM OLD.worktype_version
       OR NEW.content_digest IS DISTINCT FROM OLD.content_digest
       OR NEW.binding_revision IS DISTINCT FROM OLD.binding_revision
       OR NEW.binding_digest IS DISTINCT FROM OLD.binding_digest
       OR NEW.publish_ref IS DISTINCT FROM OLD.publish_ref
       OR NEW.entitlement_ref IS DISTINCT FROM OLD.entitlement_ref
       OR NEW.activation_ref IS DISTINCT FROM OLD.activation_ref
       OR NEW.bound_by IS DISTINCT FROM OLD.bound_by
       OR NEW.bound_at IS DISTINCT FROM OLD.bound_at
       OR NOT (OLD.active IS TRUE AND NEW.active IS FALSE) THEN
        RAISE EXCEPTION 'IMMUTABLE_SCOPE_BINDING_HISTORY_VIOLATION: only active TRUE->FALSE supersession allowed'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_worktype_scope_bindings_history
    BEFORE UPDATE OR DELETE ON t03_a1_candidate.worktype_scope_bindings
    FOR EACH ROW EXECUTE FUNCTION t03_a1_candidate.protect_scope_binding_history();

-- Protected T04 persistent transaction tables (outbox, events, fences, audit) scoped to WorkItem
CREATE TABLE t03_a1_candidate.workitem_events (
    tenant_id      TEXT NOT NULL,
    company_id     TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id     TEXT NOT NULL,
    workitem_id    TEXT NOT NULL,
    seq_no         INTEGER NOT NULL CHECK (seq_no >= 1),
    event_id       TEXT NOT NULL,
    event_type     TEXT NOT NULL,
    payload_digest TEXT NOT NULL CHECK (payload_digest ~ '^sha256:[a-f0-9]{64}$'),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, workitem_id, seq_no),
    UNIQUE (tenant_id, company_id, environment_id, project_id, workitem_id, event_id),
    UNIQUE (tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, workitem_id)
        REFERENCES t03_a1_candidate.workitem_heads (tenant_id, company_id, environment_id, project_id, workitem_id)
        ON DELETE RESTRICT
);

CREATE TABLE t03_a1_candidate.workitem_outbox (
    tenant_id      TEXT NOT NULL,
    company_id     TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id     TEXT NOT NULL,
    workitem_id    TEXT NOT NULL,
    event_id       TEXT NOT NULL,
    payload_digest TEXT NOT NULL CHECK (payload_digest ~ '^sha256:[a-f0-9]{64}$'),
    dispatched     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, workitem_id, event_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, workitem_id)
        REFERENCES t03_a1_candidate.workitem_heads (tenant_id, company_id, environment_id, project_id, workitem_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest)
        REFERENCES t03_a1_candidate.workitem_events (tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest)
        ON DELETE RESTRICT
);

CREATE TABLE t03_a1_candidate.workitem_fences (
    tenant_id       TEXT NOT NULL,
    company_id      TEXT NOT NULL,
    environment_id  TEXT NOT NULL,
    project_id      TEXT NOT NULL,
    idempotency_key TEXT NOT NULL CHECK (length(trim(idempotency_key)) > 0),
    mutation_kind   TEXT NOT NULL CHECK (mutation_kind = 'T1_PROTECTED_MUTATION'),
    request_digest  TEXT NOT NULL CHECK (request_digest ~ '^sha256:[a-f0-9]{64}$'),
    fence_digest    TEXT NOT NULL CHECK (fence_digest ~ '^sha256:[a-f0-9]{64}$'),
    workitem_id     TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, idempotency_key),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, workitem_id, idempotency_key, request_digest)
        REFERENCES t03_a1_candidate.workitem_heads (tenant_id, company_id, environment_id, project_id, workitem_id, idempotency_key, request_digest)
        ON DELETE RESTRICT
);

CREATE TABLE t03_a1_candidate.workitem_audit (
    tenant_id      TEXT NOT NULL,
    company_id     TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id     TEXT NOT NULL,
    workitem_id    TEXT NOT NULL,
    tx_id          TEXT NOT NULL,
    principal_id   TEXT NOT NULL,
    iam_session_id TEXT NOT NULL,
    action         TEXT NOT NULL,
    audit_digest   TEXT NOT NULL CHECK (audit_digest ~ '^sha256:[a-f0-9]{64}$'),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, workitem_id, tx_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, workitem_id)
        REFERENCES t03_a1_candidate.workitem_heads (tenant_id, company_id, environment_id, project_id, workitem_id)
        ON DELETE RESTRICT
);
