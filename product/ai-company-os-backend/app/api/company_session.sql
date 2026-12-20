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
