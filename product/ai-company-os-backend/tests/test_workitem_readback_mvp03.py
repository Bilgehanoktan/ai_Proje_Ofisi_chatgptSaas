"""Direction A structural readback tests; no DB, grant, receipt, or actual dispatch."""
from dataclasses import replace
import json
from pathlib import Path
import unittest

from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.research_command_review import bind_research_command, bind_research_publication_draft
from app.core.transaction.review import BASE_ROLES, WorkItemScopeDraft, valid_intent
from app.core.transaction.readback_review import (WorkItemReadbackPin, WorkItemRoleReadback,
                                                  inspect_workitem_readback,
                                                  ProjectRevisionPin, WorkTypeVersionPin,
                                                  WorkTypeScopeBindingPin, WorkItemAuthorityPins,
                                                  inspect_workitem_authority_readback)


class WorkItemReadbackTests(unittest.TestCase):
    def setUp(self):
        plan = json.loads((Path(__file__).resolve().parents[1] /
                           'fixtures/core.preview.json').read_text(encoding='utf-8'))['plan']
        rev = canonical_plan(plan)['revision']
        body = dict(worktype='RESEARCH', project_ref='demo-research-project',
                    plan_ref=plan['id'], expected_plan_revision=rev)
        binding = bind_research_command(json.dumps(body).encode(), 'key-1', max_body_bytes=4096,
                                        project_ref=body['project_ref'], approved_revision=rev,
                                        retained_plan=plan, d0_review_only=True)
        scope = WorkItemScopeDraft('synthetic-tenant', 'synthetic-company', 'A0_SAMPLE_ONLY',
                                   body['project_ref'], 'demo-human')
        self.binding, self.plan = binding, plan
        self.draft = binding.to_workitem_draft(scope, project_revision='project-v1',
                                               worktype_version='research-v1', workowner_ref='demo-owner')
        self.pin = WorkItemReadbackPin(self.draft, 'demo-request', 'demo-tx', 1, 'a'*64, 'b'*64,
                                       'demo-publish', 'demo-entitlement', 'demo-issuer', 'demo-session',
                                       'authz-v1', 2, 3)
        self.rows = tuple(WorkItemRoleReadback(role, self.pin.request_id if role == 'HEAD' else 'row-'+role,
                                               self.pin, 'demo-event' if role in ('EVENT','OUTBOX') else None)
                          for role in sorted(BASE_ROLES))

    def check(self, **changes):
        args = dict(draft=self.draft, expected=self.pin, observed=self.pin,
                    rows=self.rows, outcome_unknown=False)
        args.update(changes)
        result = inspect_workitem_readback(**args)
        self.assertFalse(result.atomicity_proven or result.committed or result.commit_allowed)
        self.assertEqual(result.physical_mapping, 'PHYSICAL_MAPPING_HOLD')
        self.assertFalse(hasattr(result, 'request_id'))
        return result

    def change_role(self, target_role, **changes):
        return tuple(replace(r, **changes) if r.role == target_role else r for r in self.rows)

    def test_match_stays_hold_and_no_commit_intent(self):
        result = self.check()
        self.assertTrue(result.structural_match)
        self.assertEqual(result.reason, 'D0_WORKITEM_READBACK_MATCH_AUTHORITY_UNPROVEN')
        self.assertFalse(valid_intent(self.draft))
        self.assertFalse(valid_intent(self.pin))

    def test_each_role_required_and_duplicate_rejected(self):
        for r in self.rows:
            with self.subTest(role=r.role):
                self.assertFalse(self.check(rows=tuple(x for x in self.rows if x != r)).structural_match)
        self.assertEqual(self.check(rows=self.rows[:-1]+(self.rows[0],)).reason,
                         'WORKITEM_DUPLICATE_ROLE_HOLD')
        self.assertFalse(self.check(rows=self.change_role('AUDIT', record_id='row-EVENT')).structural_match)

    def test_identity_scope_and_plan_drift(self):
        for scope_change in (dict(tenant_id='other'),dict(company_id='other'),
                             dict(environment_id='PROD'),dict(project_ref='other-project'),
                             dict(principal_id='demo-other')):
            with self.subTest(scope_change=scope_change):
                other = replace(self.draft, scope=replace(self.draft.scope, **scope_change))
                self.assertFalse(self.check(observed=replace(self.pin, draft=other)).structural_match)
        for changes in (dict(project_revision='project-v2'),dict(worktype_version='research-v2'),
                        dict(workowner_ref='demo-other'),dict(plan_ref='other-plan'),
                        dict(plan_digest='c'*64),dict(idempotency_key='key-2')):
            with self.subTest(changes=changes):
                self.assertFalse(self.check(observed=replace(self.pin, draft=replace(self.draft, **changes))).structural_match)

    def test_direct_workitem_rejects_noncanonical_project_and_plan_ids(self):
        from app.core.transaction.review import inspect_workitem_request
        from app.core.transaction.port import LogicalT1Coordinator

        def forbidden_transaction():
            self.fail('D0 WorkItem review must not enter a transaction')

        coordinator = LogicalT1Coordinator(forbidden_transaction)
        for draft in (
            replace(self.draft, scope=replace(self.draft.scope, project_ref='demo:project')),
            replace(self.draft, scope=replace(self.draft.scope, project_ref='demo.project')),
            replace(self.draft, plan_ref='demo:plan'),
            replace(self.draft, plan_ref='demo.plan'),
        ):
            with self.subTest(draft=draft):
                pin = replace(self.pin, draft=draft)
                rows = tuple(replace(row, pin=pin) for row in self.rows)
                self.assertFalse(inspect_workitem_request(draft).structural_match)
                self.assertFalse(coordinator.review_workitem_request(draft).structural_match)
                self.assertEqual(self.check(draft=draft, expected=pin, observed=pin, rows=rows).reason,
                                 'WORKITEM_DRAFT_HOLD')
                self.assertEqual(self.authority_check(pin, draft=draft, rows=rows).reason,
                                 'WORKITEM_DRAFT_HOLD')
        self.assertTrue(coordinator.review_workitem_request(self.draft).structural_match)
        self.assertTrue(self.check().structural_match)

    def test_consistent_non_sample_project_cannot_match_direct_readbacks(self):
        from app.core.transaction.review import inspect_workitem_request
        from app.core.transaction.port import LogicalT1Coordinator
        def forbidden_transaction():
            self.fail('D0 review must not open a transaction')
        coordinator = LogicalT1Coordinator(forbidden_transaction)
        for project_ref in ('project-a', 'demo_project', 'Demo-project'):
            with self.subTest(project_ref=project_ref):
                draft = replace(self.draft, scope=replace(self.draft.scope, project_ref=project_ref))
                pin = self.authority_pin()
                authorities = replace(pin.authorities, project=replace(pin.authorities.project, project_ref=project_ref))
                pin = replace(pin, draft=draft, authorities=authorities)
                rows = tuple(replace(r, pin=pin) for r in self.rows)
                self.assertFalse(inspect_workitem_request(draft).structural_match)
                self.assertFalse(coordinator.review_workitem_request(draft).structural_match)
                self.assertEqual(self.check(draft=draft, expected=pin, observed=pin, rows=rows).reason,
                                 'WORKITEM_DRAFT_HOLD')
                self.assertEqual(self.authority_check(pin, draft=draft, rows=rows).reason,
                                 'WORKITEM_DRAFT_HOLD')

    def test_expected_draft_and_readback_digest(self):
        for changes in (dict(request_id='other-request'),dict(transaction_ref='other-tx'),
                        dict(version=2),dict(version=True),dict(request_digest='c'*64),
                        dict(worktype_digest='c'*64),dict(publish_ref='other-publish'),
                        dict(entitlement_ref='other-entitlement'),dict(issuer_ref='other-issuer'),
                        dict(session_ref='other-session'),dict(authz_revision='authz-v2'),
                        dict(policy_epoch=3),dict(witness_epoch=4)):
            with self.subTest(changes=changes):
                self.assertFalse(self.check(observed=replace(self.pin, **changes)).structural_match)
        self.assertFalse(self.check(expected=None).structural_match)
        self.assertFalse(self.check(observed=None).structural_match)
        self.assertFalse(self.check(draft=replace(self.draft, idempotency_key='other-key')).structural_match)

    def test_each_role_bound_to_same_pin(self):
        for role in BASE_ROLES:
            with self.subTest(role=role):
                self.assertFalse(self.check(rows=self.change_role(role, pin=replace(self.pin, transaction_ref='other-tx'))).structural_match)
                self.assertFalse(self.check(rows=self.change_role(role, pin=replace(self.pin, request_digest='c'*64))).structural_match)
        self.assertEqual(self.check(rows=self.change_role('HEAD', record_id='other-head')).reason,
                         'WORKITEM_HEAD_REFERENCE_HOLD')

    def test_event_outbox_link_and_no_dispatch(self):
        self.assertEqual(self.check(rows=self.change_role('OUTBOX', event_ref='other-event')).reason,
                         'WORKITEM_EVENT_OUTBOX_LINK_HOLD')
        self.assertFalse(self.check(rows=self.change_role('EVENT', event_ref=None)).structural_match)
        self.assertFalse(self.check(rows=self.change_role('OUTBOX', dispatchable=True)).structural_match)
        self.assertFalse(self.check(rows=self.change_role('AUDIT', event_ref='demo-event')).structural_match)
        self.assertFalse(self.check(rows=self.change_role('AUDIT', role='ADMISSION')).structural_match)

    def test_unknown_and_absence_never_match(self):
        self.assertEqual(self.check(outcome_unknown=True).reason, 'WORKITEM_UNKNOWN_RECONCILIATION_HOLD')
        self.assertFalse(self.check(outcome_unknown=None).structural_match)
        self.assertFalse(self.check(rows=()).structural_match)
        self.assertFalse(self.check(rows=list(self.rows)).structural_match)


    def authority_pin(self):
        s = self.draft.scope
        scope = (s.tenant_id, s.company_id, s.environment_id)
        refs = WorkItemAuthorityPins(
            ProjectRevisionPin(scope, s.project_ref, self.draft.project_revision,
                               'c'*64, self.draft.workowner_ref),
            WorkTypeVersionPin(self.draft.worktype, self.draft.worktype_version,
                               self.pin.worktype_digest, 'd'*64, self.pin.publish_ref),
            WorkTypeScopeBindingPin(scope, self.draft.worktype, self.draft.worktype_version,
                                    self.pin.worktype_digest, 'binding-v1', 'e'*64,
                                    self.pin.publish_ref, self.pin.entitlement_ref, None))
        return replace(self.pin, authorities=refs)

    def authority_check(self, pin=None, **changes):
        pin = self.authority_pin() if pin is None else pin
        args = dict(draft=self.draft, expected=pin, observed=pin,
                    rows=tuple(replace(r, pin=pin) for r in self.rows), outcome_unknown=False)
        args.update(changes)
        result = inspect_workitem_authority_readback(**args)
        self.assertFalse(result.atomicity_proven or result.committed or result.commit_allowed)
        self.assertEqual(result.physical_mapping, 'PHYSICAL_MAPPING_HOLD')
        self.assertFalse(hasattr(result, 'request_id'))
        return result

    def test_a1_complete_links_remain_hold(self):
        result = self.authority_check()
        self.assertTrue(result.structural_match)
        self.assertEqual(result.reason, 'D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD')
        self.assertFalse(valid_intent(self.authority_pin()))
        self.assertFalse(self.authority_check(self.pin).structural_match)
        self.assertFalse(self.authority_check(outcome_unknown=True).structural_match)

    def test_reviewed_publication_digests_bind_authority_readback(self):
        package = (Path(__file__).resolve().parents[1] /
                   'fixtures/research.worktype.publication_candidate.json').read_bytes()
        candidate, self.draft = bind_research_publication_draft(
            self.binding, package, self.plan, self.draft.scope,
            project_revision=self.draft.project_revision, workowner_ref=self.draft.workowner_ref)
        self.pin = replace(self.pin, draft=self.draft, worktype_digest=candidate.content_digest)
        pin = self.authority_pin()
        refs = pin.authorities
        pin = replace(pin, authorities=replace(
            refs, worktype=replace(refs.worktype, provenance_digest=candidate.provenance_digest)))
        self.assertTrue(self.authority_check(pin).structural_match)
        refs = pin.authorities
        for changes in (dict(content_digest='4'*64), dict(provenance_digest='5'*64)):
            with self.subTest(changes=changes):
                version = replace(refs.worktype, **changes)
                binding = replace(refs.binding, content_digest=version.content_digest)
                other = replace(pin, worktype_digest=version.content_digest,
                                authorities=replace(refs, worktype=version, binding=binding))
                self.assertEqual(self.authority_check(other).reason,
                                 'WORKITEM_PUBLICATION_DIGEST_MISMATCH_HOLD')
        partial = replace(self.draft, worktype_provenance_digest=None)
        self.assertEqual(self.authority_check(pin, draft=partial).reason, 'WORKITEM_DRAFT_HOLD')

    def test_a1_project_key_revision_and_owner(self):
        pin = self.authority_pin()
        refs = pin.authorities
        for changes in (dict(scope=('other', *refs.project.scope[1:])),
                        dict(project_ref='other-project'), dict(revision='other-rev'),
                        dict(workowner_ref='other-owner'), dict(revision_digest='invalid')):
            with self.subTest(changes=changes):
                modified = replace(refs, project=replace(refs.project, **changes))
                self.assertEqual(self.authority_check(replace(pin, authorities=modified)).reason,
                                 'WORKITEM_PROJECT_REVISION_LINK_HOLD')

    def test_a1_catalog_key_content_and_publish(self):
        pin = self.authority_pin()
        refs = pin.authorities
        for changes in (dict(worktype_id='OTHER'), dict(version='other-v'),
                        dict(content_digest='f'*64), dict(provenance_digest='invalid'),
                        dict(publish_ref='other-publish')):
            with self.subTest(changes=changes):
                modified = replace(refs, worktype=replace(refs.worktype, **changes))
                self.assertEqual(self.authority_check(replace(pin, authorities=modified)).reason,
                                 'WORKITEM_CATALOG_VERSION_LINK_HOLD')

    def test_a1_binding_scope_version_and_entitlement(self):
        pin = self.authority_pin()
        refs = pin.authorities
        for changes in (dict(scope=('synthetic-tenant', 'other', 'A0_SAMPLE_ONLY')),
                        dict(scope=(*refs.binding.scope[:2], 'PROD')), dict(worktype_id='OTHER'),
                        dict(version='other-v'), dict(content_digest='f'*64), dict(revision=''),
                        dict(binding_digest='invalid'), dict(publish_ref='other-publish'),
                        dict(entitlement_ref='other-entitlement'), dict(activation_ref='')):
            with self.subTest(changes=changes):
                modified = replace(refs, binding=replace(refs.binding, **changes))
                self.assertEqual(self.authority_check(replace(pin, authorities=modified)).reason,
                                 'WORKITEM_SCOPE_BINDING_LINK_HOLD')

    def test_a1_authority_pins_must_match_every_role(self):
        pin = self.authority_pin()
        refs = pin.authorities
        other = replace(pin, authorities=replace(refs, binding=replace(refs.binding, revision='binding-v2')))
        self.assertFalse(self.authority_check(pin, observed=other).structural_match)
        for role in BASE_ROLES:
            with self.subTest(role=role):
                rows = tuple(replace(r, pin=other if r.role == role else pin) for r in self.rows)
                self.assertFalse(self.authority_check(pin, rows=rows).structural_match)
        self.assertFalse(self.authority_check(pin, rows=self.rows).structural_match)


    def test_base_readback_rejects_consistent_wrong_publication_content(self):
        package = (Path(__file__).resolve().parents[1] /
                   'fixtures/research.worktype.publication_candidate.json').read_bytes()
        candidate, self.draft = bind_research_publication_draft(
            self.binding, package, self.plan, self.draft.scope,
            project_revision=self.draft.project_revision, workowner_ref=self.draft.workowner_ref)
        good = replace(self.pin, draft=self.draft, worktype_digest=candidate.content_digest)
        wrong = replace(good, worktype_digest='f'*64)
        rows = tuple(replace(r, pin=wrong) for r in self.rows)
        result = self.check(expected=wrong, observed=wrong, rows=rows)
        self.assertFalse(result.structural_match)
        self.assertEqual(result.reason, 'WORKITEM_PUBLICATION_DIGEST_MISMATCH_HOLD')

    def test_base_readback_accepts_exact_publication_as_d0_only(self):
        package = (Path(__file__).resolve().parents[1] /
                   'fixtures/research.worktype.publication_candidate.json').read_bytes()
        candidate, self.draft = bind_research_publication_draft(
            self.binding, package, self.plan, self.draft.scope,
            project_revision=self.draft.project_revision, workowner_ref=self.draft.workowner_ref)
        good = replace(self.pin, draft=self.draft, worktype_digest=candidate.content_digest)
        rows = tuple(replace(r, pin=good) for r in self.rows)
        result = self.check(expected=good, observed=good, rows=rows)
        self.assertTrue(result.structural_match)
        self.assertEqual(result.reason, 'D0_WORKITEM_READBACK_MATCH_AUTHORITY_UNPROVEN')
        for role in BASE_ROLES:
            with self.subTest(role=role):
                wrong = replace(good, worktype_digest='f'*64)
                drifted = tuple(replace(r, pin=wrong) if r.role == role else r for r in rows)
                self.assertEqual(self.check(expected=good, observed=good, rows=drifted).reason,
                                 'WORKITEM_ROLE_PIN_MISMATCH_HOLD')


    def test_base_readback_rejects_consistent_invalid_authority_links(self):
        pin = self.authority_pin()
        refs = pin.authorities
        cases = (
            (replace(refs, project=replace(refs.project, scope=('other', *refs.project.scope[1:]))),
             'WORKITEM_PROJECT_REVISION_LINK_HOLD'),
            (replace(refs, project=replace(refs.project, workowner_ref='other-owner')),
             'WORKITEM_PROJECT_REVISION_LINK_HOLD'),
            (replace(refs, worktype=replace(refs.worktype, publish_ref='other-publish')),
             'WORKITEM_CATALOG_VERSION_LINK_HOLD'),
            (replace(refs, binding=replace(refs.binding, entitlement_ref='other-entitlement')),
             'WORKITEM_SCOPE_BINDING_LINK_HOLD'),
            (replace(refs, binding=replace(refs.binding, scope=(*refs.binding.scope[:2], 'PROD'))),
             'WORKITEM_SCOPE_BINDING_LINK_HOLD'),
            ('invalid', 'WORKITEM_AUTHORITY_REFERENCE_HOLD'),
        )
        for authority, reason in cases:
            with self.subTest(reason=reason, authority=authority):
                wrong = replace(pin, authorities=authority)
                rows = tuple(replace(r, pin=wrong) for r in self.rows)
                self.assertEqual(self.check(expected=wrong, observed=wrong, rows=rows).reason, reason)
                self.assertFalse(self.check(expected=wrong, observed=wrong, rows=rows).structural_match)

    def test_base_readback_checks_optional_publication_provenance(self):
        package = (Path(__file__).resolve().parents[1] /
                   'fixtures/research.worktype.publication_candidate.json').read_bytes()
        candidate, self.draft = bind_research_publication_draft(
            self.binding, package, self.plan, self.draft.scope,
            project_revision=self.draft.project_revision, workowner_ref=self.draft.workowner_ref)
        self.pin = replace(self.pin, draft=self.draft, worktype_digest=candidate.content_digest)
        pin = self.authority_pin()
        refs = pin.authorities
        good = replace(pin, authorities=replace(refs, worktype=replace(
            refs.worktype, provenance_digest=candidate.provenance_digest)))
        rows = tuple(replace(r, pin=good) for r in self.rows)
        self.assertTrue(self.check(expected=good, observed=good, rows=rows).structural_match)
        bad = replace(good, authorities=replace(good.authorities, worktype=replace(
            good.authorities.worktype, provenance_digest='5'*64)))
        rows = tuple(replace(r, pin=bad) for r in self.rows)
        self.assertEqual(self.check(expected=bad, observed=bad, rows=rows).reason,
                         'WORKITEM_PUBLICATION_DIGEST_MISMATCH_HOLD')


class _EqualityText(str):
    def __eq__(self, other):
        raise AssertionError('Untrusted equality invoked')
    def __ne__(self, other):
        raise AssertionError('Untrusted equality invoked')
    __hash__ = str.__hash__


class WorkItemExactAuthorityTests(unittest.TestCase):
    setUp = WorkItemReadbackTests.setUp
    check = WorkItemReadbackTests.check
    change_role = WorkItemReadbackTests.change_role
    authority_pin = WorkItemReadbackTests.authority_pin
    authority_check = WorkItemReadbackTests.authority_check
    def test_readback_plain_identity_and_digest_values(self):
        for field in ('request_id', 'transaction_ref', 'request_digest', 'worktype_digest',
                      'publish_ref', 'entitlement_ref', 'issuer_ref', 'session_ref', 'authz_revision'):
            with self.subTest(field=field):
                bad = replace(self.pin, **{field: _EqualityText(getattr(self.pin, field))})
                self.assertFalse(self.check(observed=bad).structural_match)

    def test_readback_role_record_event_values(self):
        for role, field, value in (('HEAD', 'record_id', self.pin.request_id),
                                   ('AUDIT', 'record_id', 'row-AUDIT'),
                                   ('EVENT', 'event_ref', 'demo-event'),
                                   ('OUTBOX', 'event_ref', 'demo-event')):
            with self.subTest(role=role, field=field):
                self.assertFalse(self.check(rows=self.change_role(role, **{field: _EqualityText(value)})).structural_match)

    def test_project_authority_exact_shape_before_comparison(self):
        pin = self.authority_pin()
        refs = pin.authorities
        for changes in ({'scope': (_EqualityText(refs.project.scope[0]), *refs.project.scope[1:])},
                        *({field: _EqualityText(getattr(refs.project, field))} for field in
                          ('project_ref', 'revision', 'revision_digest', 'workowner_ref'))):
            with self.subTest(changes=changes):
                bad = replace(pin, authorities=replace(refs, project=replace(refs.project, **changes)))
                self.assertFalse(self.authority_check(bad).structural_match)

    def test_catalog_binding_authority_exact_shape_before_comparison(self):
        pin = self.authority_pin()
        refs = pin.authorities
        for name, fields in (('worktype', ('worktype_id', 'version', 'content_digest', 'provenance_digest', 'publish_ref')),
                             ('binding', ('worktype_id', 'version', 'content_digest', 'revision', 'binding_digest', 'publish_ref', 'entitlement_ref'))):
            obj = getattr(refs, name)
            for field in fields:
                with self.subTest(name=name, field=field):
                    bad = replace(pin, authorities=replace(refs, **{name: replace(obj, **{field: _EqualityText(getattr(obj, field))})}))
                    self.assertFalse(self.authority_check(bad).structural_match)
        for changes in ({'scope': (_EqualityText(refs.binding.scope[0]), *refs.binding.scope[1:])},
                        {'activation_ref': _EqualityText('demo-activation')}):
            with self.subTest(changes=changes):
                bad = replace(pin, authorities=replace(refs, binding=replace(refs.binding, **changes)))
                self.assertFalse(self.authority_check(bad).structural_match)

    def test_nested_authorities_checked_on_observed_and_every_role(self):
        pin = self.authority_pin()
        refs = pin.authorities
        class ForeignAuthority:
            def __eq__(self, other):
                raise AssertionError('Untrusted authority compared')
            def __ne__(self, other):
                raise AssertionError('Untrusted authority compared')
        for bad_ref in (ForeignAuthority(), replace(refs, project=ForeignAuthority()),
                        replace(refs, worktype=replace(refs.worktype, version=_EqualityText(refs.worktype.version)))):
            with self.subTest(bad_ref=type(bad_ref).__name__):
                bad = replace(pin, authorities=bad_ref)
                self.assertFalse(self.authority_check(pin, observed=bad).structural_match)
                for target in BASE_ROLES:
                    rows = tuple(replace(r, pin=bad if r.role == target else pin) for r in self.rows)
                    self.assertFalse(self.authority_check(pin, rows=rows).structural_match)


if __name__ == '__main__':
    unittest.main()
