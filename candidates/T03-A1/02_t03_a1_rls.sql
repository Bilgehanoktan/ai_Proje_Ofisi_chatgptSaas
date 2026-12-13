-- T03-A1 + T04 Direct-Login ENABLE + FORCE RLS Policies (Isolated DEV Candidate)
-- Mirrors D4-R2 direct-login tenant isolation (current_user = session_user, zero GUC authority).

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'project_heads',
        'project_revisions',
        'worktype_scope_bindings',
        'workitem_heads',
        'workitem_events',
        'workitem_outbox',
        'workitem_fences',
        'workitem_audit'
    ]
    LOOP
        EXECUTE format('ALTER TABLE t03_a1_candidate.%I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE t03_a1_candidate.%I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format(
            'CREATE POLICY t03_scope_isolation ON t03_a1_candidate.%I FOR ALL '
            'TO t03_run_a, t03_run_b '
            'USING (current_user = session_user AND ('
            '  (session_user = ''t03_run_a'' AND (tenant_id, company_id, environment_id) = (''ten_a'', ''cmp_a'', ''DEV'')) OR '
            '  (session_user = ''t03_run_b'' AND (tenant_id, company_id, environment_id) = (''ten_b'', ''cmp_b'', ''DEV''))'
            ')) '
            'WITH CHECK (current_user = session_user AND ('
            '  (session_user = ''t03_run_a'' AND (tenant_id, company_id, environment_id) = (''ten_a'', ''cmp_a'', ''DEV'')) OR '
            '  (session_user = ''t03_run_b'' AND (tenant_id, company_id, environment_id) = (''ten_b'', ''cmp_b'', ''DEV''))'
            '))',
            tbl
        );
    END LOOP;
END
$$;
