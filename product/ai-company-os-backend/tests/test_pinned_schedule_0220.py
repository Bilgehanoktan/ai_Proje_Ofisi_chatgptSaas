"""Exact pure scheduler checks for 0220; no database or real dispatch."""
from dataclasses import replace
from unittest import TestCase
from app.core.agent_runtime.lifecycle import Scope, RunObservation, RunState
from app.core.agent_runtime.scheduler_review import inspect_schedule, inspect_pinned_schedule
from app.core.orchestrator.engine import canonical_plan

PLAN={'id':'plan-0220','worktype':'RESEARCH','tasks':[
    {'id':'a','label':'Research','role':'research','depends_on':[]},
    {'id':'b','label':'Analysis','role':'engineer','depends_on':['a']},
    {'id':'q','label':'QA','role':'qa','depends_on':['b']},
    {'id':'v','label':'IV','role':'independent-verifier','depends_on':['q']},
    {'id':'h','label':'Release','role':'human-authority','depends_on':['v']}]}

def initial():
    rev=canonical_plan(PLAN)['revision']
    return tuple(RunObservation(Scope('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY',
        rev,t,'demo-run-'+t,'demo-agent-'+t,'demo-principal-'+t),RunState.QUEUED,0,0)
        for t in ('a','b','q'))

class PinnedScheduleTests(TestCase):
    def test_root_ready_only_no_grant(self):
        rows=initial(); r=inspect_pinned_schedule(PLAN,rows,rows)
        self.assertEqual(r.ready,('a',))
        self.assertEqual(r.decision,'HOLD')
        self.assertFalse(r.claim_allowed or r.dispatch_allowed)
    def test_bare_success_legacy_vs_pinned(self):
        rows=initial(); changed=(replace(rows[0],state=RunState.SUCCEEDED,version=4),*rows[1:])
        self.assertEqual(inspect_schedule(PLAN,changed).ready,('b',))
        with self.assertRaisesRegex(ValueError,'SUCCESS_PROOF'):
            inspect_pinned_schedule(PLAN,changed,rows)
    def test_running_root_blocks_children(self):
        rows=initial(); changed=(replace(rows[0],state=RunState.RUNNING,version=2),*rows[1:])
        self.assertEqual(inspect_pinned_schedule(PLAN,changed,rows).ready,())
    def test_failed_root_blocks_children(self):
        rows=initial(); changed=(replace(rows[0],state=RunState.FAILED,version=3),*rows[1:])
        self.assertEqual(inspect_pinned_schedule(PLAN,changed,rows).ready,())
    def test_wrong_principal(self):
        rows=initial(); changed=(replace(rows[0],scope=replace(rows[0].scope,principal_id='demo-other')),*rows[1:])
        with self.assertRaisesRegex(ValueError,'IDENTITY'):
            inspect_pinned_schedule(PLAN,changed,rows)
    def test_wrong_agent(self):
        rows=initial(); changed=(replace(rows[0],scope=replace(rows[0].scope,agent_instance_id='demo-other')),*rows[1:])
        with self.assertRaisesRegex(ValueError,'IDENTITY'):
            inspect_pinned_schedule(PLAN,changed,rows)
    def test_wrong_attempt(self):
        rows=initial(); changed=(replace(rows[0],attempt=1),*rows[1:])
        with self.assertRaisesRegex(ValueError,'IDENTITY'):
            inspect_pinned_schedule(PLAN,changed,rows)
    def test_regressed_version(self):
        rows=initial(); pins=(replace(rows[0],version=2),*rows[1:])
        with self.assertRaisesRegex(ValueError,'IDENTITY'):
            inspect_pinned_schedule(PLAN,rows,pins)
    def test_missing_roster(self):
        rows=initial()
        with self.assertRaisesRegex(ValueError,'INCOMPLETE_RUN_SET'):
            inspect_pinned_schedule(PLAN,rows[:-1],rows)
    def test_wrong_initial_state(self):
        rows=initial(); pins=(replace(rows[0],state=RunState.RUNNING),*rows[1:])
        with self.assertRaisesRegex(ValueError,'INITIAL'):
            inspect_pinned_schedule(PLAN,rows,pins)
    def test_forged_descendant(self):
        rows=initial(); changed=(rows[0],replace(rows[1],state=RunState.RUNNING,version=2),rows[2])
        with self.assertRaisesRegex(ValueError,'CAUSAL_ORDER'):
            inspect_pinned_schedule(PLAN,changed,rows)
    def test_wrong_revision(self):
        rows=initial(); changed=(replace(rows[0],scope=replace(rows[0].scope,plan_revision='sha256:'+'0'*64)),*rows[1:])
        with self.assertRaisesRegex(ValueError,'RUN_BINDING'):
            inspect_pinned_schedule(PLAN,changed,rows)

    def test_same_version_changed_root_state_rejected(self):
        rows=initial()
        for state in (RunState.ADMITTED, RunState.RUNNING, RunState.FAILED):
            with self.subTest(state=state):
                changed=(replace(rows[0],state=state),*rows[1:])
                with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_STATE_VERSION_HOLD'):
                    inspect_pinned_schedule(PLAN,changed,rows)

    def test_same_version_stopped_child_rejected(self):
        rows=initial()
        for state in (RunState.CANCELLED, RunState.TIMED_OUT):
            with self.subTest(state=state):
                changed=(rows[0],replace(rows[1],state=state),rows[2])
                with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_STATE_VERSION_HOLD'):
                    inspect_pinned_schedule(PLAN,changed,rows)

    def test_nonzero_pin_version_drift_rejected(self):
        rows=tuple(replace(r,version=7) for r in initial())
        changed=(replace(rows[0],state=RunState.RUNNING),*rows[1:])
        with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_STATE_VERSION_HOLD'):
            inspect_pinned_schedule(PLAN,changed,rows)

    def test_unchanged_nonzero_pin_remains_ready_only(self):
        rows=tuple(replace(r,version=7) for r in initial())
        review=inspect_pinned_schedule(PLAN,rows,rows)
        self.assertEqual(review.ready,('a',))
        self.assertEqual(review.decision,'HOLD')
        self.assertFalse(review.claim_allowed or review.dispatch_allowed)

    def test_advanced_stop_remains_hold_only(self):
        rows=initial()
        changed=(rows[0],replace(rows[1],state=RunState.CANCELLED,version=1),rows[2])
        review=inspect_pinned_schedule(PLAN,changed,rows)
        self.assertEqual(review.ready,('a',))
        self.assertEqual(review.decision,'HOLD')
        self.assertFalse(review.claim_allowed or review.dispatch_allowed)

    def test_advanced_queued_head_cannot_reenter_same_attempt(self):
        rows=initial()
        changed=(replace(rows[0],version=1),*rows[1:])
        with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_QUEUE_REENTRY_HOLD'):
            inspect_pinned_schedule(PLAN,changed,rows)

    def test_created_after_queued_rejected(self):
        rows=initial()
        changed=(replace(rows[0],state=RunState.CREATED,version=1),*rows[1:])
        with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_QUEUE_REENTRY_HOLD'):
            inspect_pinned_schedule(PLAN,changed,rows)

    def test_exhausted_version_is_not_ready(self):
        rows=initial()
        changed=(replace(rows[0],version=2**63-1),*rows[1:])
        for review in (inspect_schedule(PLAN,changed),
                       inspect_pinned_schedule(PLAN,changed,changed)):
            self.assertEqual(review.ready,())
            self.assertEqual(review.decision,'HOLD')
            self.assertFalse(review.claim_allowed or review.dispatch_allowed)

    def test_pinned_state_requires_minimum_transition_distance(self):
        rows=tuple(replace(r,version=7) for r in initial())
        for state, minimum in ((RunState.PLANNING,2), (RunState.RUNNING,2),
                               (RunState.WAITING_APPROVAL,3), (RunState.VERIFYING,3),
                               (RunState.FAILED,3)):
            with self.subTest(state=state):
                changed=(replace(rows[0],state=state,version=7+minimum-1),*rows[1:])
                with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_STATE_VERSION_HOLD'):
                    inspect_pinned_schedule(PLAN,changed,rows)

    def test_reachable_states_at_or_above_minimum_remain_hold_only(self):
        rows=tuple(replace(r,version=7) for r in initial())
        for state, minimum in ((RunState.ADMITTED,1), (RunState.PLANNING,2),
                               (RunState.RUNNING,2), (RunState.WAITING_APPROVAL,3),
                               (RunState.VERIFYING,3), (RunState.FAILED,3),
                               (RunState.CANCELLED,1), (RunState.TIMED_OUT,1)):
            for extra in (0,2):
                with self.subTest(state=state,extra=extra):
                    changed=(replace(rows[0],state=state,version=7+minimum+extra),*rows[1:])
                    result=inspect_pinned_schedule(PLAN,changed,rows)
                    self.assertEqual(result.ready,())
                    self.assertEqual(result.decision,'HOLD')
                    self.assertFalse(result.claim_allowed or result.dispatch_allowed)
