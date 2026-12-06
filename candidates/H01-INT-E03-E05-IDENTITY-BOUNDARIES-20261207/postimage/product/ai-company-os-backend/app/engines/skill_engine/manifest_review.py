"""R08 D08: disabled skill manifest review; no install, loader or capability grant."""
from dataclasses import dataclass
from app.core.agent_runtime.lifecycle import Scope, valid_scope, token
from app.core.transaction.review import digest_ok


@dataclass(frozen=True)
class SkillManifestSample:
    scope: Scope
    skill_id: str
    version: str
    manifest_digest: str
    input_schema_digest: str
    output_schema_digest: str
    tool_ids: tuple[str, ...]
    g7_ref: str | None = None
    g8_ref: str | None = None
    enabled: bool = False


@dataclass(frozen=True)
class SkillReview:
    reason: str
    structural_match: bool = False
    status: str = 'QUARANTINED'
    enabled: bool = False
    grant_created: bool = False
    tool_allowed: bool = False


def _plain_scope(scope: object) -> bool:
    return (type(scope) is Scope and all(type(v) is str for v in (
        scope.tenant_id, scope.company_id, scope.environment_id, scope.plan_revision,
        scope.task_id, scope.run_id, scope.agent_instance_id, scope.principal_id))
        and valid_scope(scope))


def valid_manifest(m: object) -> bool:
    # Match the exact value-record boundary already used by Model Gateway pins.
    return (type(m) is SkillManifestSample and _plain_scope(m.scope)
            and all(type(x) is str and token(x) for x in (m.skill_id,m.version))
            and all(type(x) is str and digest_ok(x) for x in (m.manifest_digest,m.input_schema_digest,m.output_schema_digest))
            and type(m.tool_ids) is tuple and len(m.tool_ids) <= 128
            and all(type(x) is str and token(x) for x in m.tool_ids) and len(set(m.tool_ids)) == len(m.tool_ids)
            and all(x is None or (type(x) is str and token(x)) for x in (m.g7_ref,m.g8_ref)) and type(m.enabled) is bool)


def inspect_skill(m: SkillManifestSample, reference: SkillManifestSample | None,
                  expected_scope: Scope) -> SkillReview:
    if not _plain_scope(expected_scope) or not valid_manifest(m) or not valid_manifest(reference):
        return SkillReview('SKILL_MANIFEST_REFERENCE_INVALID')
    if m.scope != expected_scope or reference.scope != expected_scope or m != reference:
        return SkillReview('SKILL_PIN_SCOPE_MISMATCH')
    if m.enabled:
        return SkillReview('SKILL_ENABLE_PROHIBITED')
    return SkillReview('F0_REVIEW_RECEIPT_ABSENT', structural_match=True)
