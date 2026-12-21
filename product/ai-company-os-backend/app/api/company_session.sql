CREATE TABLE pilot_identity (
    kind text NOT NULL CHECK (kind IN ('account','session','invite')),
    fingerprint text NOT NULL,
    tenant_id text NOT NULL,
    payload jsonb NOT NULL,
    CHECK (payload->>'tenant_id' = tenant_id),
    PRIMARY KEY (kind,fingerprint)
);
CREATE INDEX pilot_identity_tenant ON pilot_identity(tenant_id);
REVOKE ALL ON pilot_identity FROM PUBLIC;

-- Provisioned by the identity/admission service, never the HTTP runtime.
CREATE TABLE company_owner_link (
    tenant_id text NOT NULL, company_id text NOT NULL, environment_id text NOT NULL,
    project_id text NOT NULL, principal_id text NOT NULL,
    account_tenant text NOT NULL, account_user text NOT NULL,
    PRIMARY KEY (tenant_id,company_id,environment_id,project_id,principal_id)
);
CREATE VIEW active_company_owner WITH (security_barrier=true) AS
SELECT l.tenant_id,l.company_id,l.environment_id,l.project_id,l.principal_id
FROM company_owner_link l JOIN pilot_identity a
ON a.kind='account' AND a.tenant_id=l.account_tenant AND a.payload->>'user_id'=l.account_user
WHERE a.payload->>'status'='ACTIVE' AND a.payload->>'role'='OWNER'
AND l.tenant_id=current_setting('app.tenant_id',true)
AND l.company_id=current_setting('app.company_id',true)
AND l.environment_id=current_setting('app.environment_id',true)
AND l.project_id=current_setting('app.project_id',true);
CREATE TABLE company_dispatch_admission (
    tenant_id text NOT NULL, company_id text NOT NULL, environment_id text NOT NULL,
    project_id text NOT NULL, principal_id text NOT NULL, authz_revision text NOT NULL,
    session_id text NOT NULL, request_digest text NOT NULL,
    expires_at timestamptz NOT NULL, consumed_by text,
    PRIMARY KEY (tenant_id,company_id,environment_id,project_id,principal_id,request_digest)
);
ALTER TABLE company_dispatch_admission ENABLE ROW LEVEL SECURITY;
CREATE POLICY dispatch_scope ON company_dispatch_admission USING (
    tenant_id=current_setting('app.tenant_id',true)
    AND company_id=current_setting('app.company_id',true)
    AND environment_id=current_setting('app.environment_id',true)
    AND project_id=current_setting('app.project_id',true)
);
REVOKE ALL ON company_owner_link,active_company_owner,company_dispatch_admission FROM PUBLIC;

CREATE TABLE company_spend (
    tenant_id text NOT NULL, company_id text NOT NULL, environment_id text NOT NULL,
    amount bigint NOT NULL DEFAULT 0 CHECK (amount >= 0),
    PRIMARY KEY (tenant_id,company_id,environment_id)
);
ALTER TABLE company_spend ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_spend FORCE ROW LEVEL SECURITY;
CREATE POLICY spend_scope ON company_spend USING (
    tenant_id = current_setting('app.tenant_id',true)
    AND company_id = current_setting('app.company_id',true)
    AND environment_id = current_setting('app.environment_id',true)
);

CREATE TABLE company_world (
    tenant_id text NOT NULL, company_id text NOT NULL,
    environment_id text NOT NULL, project_id text NOT NULL,
    revision bigint NOT NULL, state jsonb,
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id)
);
ALTER TABLE company_world ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_world FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON company_world USING (
    tenant_id = current_setting('app.tenant_id', true)
    AND company_id = current_setting('app.company_id', true)
    AND environment_id = current_setting('app.environment_id', true)
    AND project_id = current_setting('app.project_id', true)
);
CREATE TABLE company_journal (
    tenant_id text NOT NULL, company_id text NOT NULL,
    environment_id text NOT NULL, project_id text NOT NULL,
    revision bigint NOT NULL, actor text NOT NULL, route text NOT NULL, recorded_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, revision)
);
ALTER TABLE company_journal ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_journal FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON company_journal USING (
    tenant_id = current_setting('app.tenant_id', true)
    AND company_id = current_setting('app.company_id', true)
    AND environment_id = current_setting('app.environment_id', true)
    AND project_id = current_setting('app.project_id', true)
);
