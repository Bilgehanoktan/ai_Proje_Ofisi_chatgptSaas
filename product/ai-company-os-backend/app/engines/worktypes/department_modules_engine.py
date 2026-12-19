"""Alan 17: Remaining 6 Business Department Modules (DOCUMENT, SOFTWARE, MARKETING, SALES, HR, MANAGEMENT).

Each module executes a deterministic, schema-validated, tenant-scoped workflow returning
a structured business deliverable, audit digest, and QA gate status without external egress.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


class DepartmentModuleError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


SUPPORTED_MODULES = frozenset({"DOCUMENT", "SOFTWARE", "MARKETING", "SALES", "HR", "MANAGEMENT"})


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def execute_department_module(
    *,
    module_id: str,
    tenant_id: str,
    project_id: str,
    title: str,
    inputs: dict[str, Any],
) -> dict[str, Any]:
    mod = str(module_id).upper().strip()
    if mod not in SUPPORTED_MODULES:
        raise DepartmentModuleError(f"UNKNOWN_DEPARTMENT_MODULE:{mod}")
    if not tenant_id or not project_id or not title or not isinstance(inputs, dict):
        raise DepartmentModuleError("DEPARTMENT_MODULE_INPUT_INVALID")

    if mod == "DOCUMENT":
        doc_type = str(inputs.get("doc_type", "POLICY")).upper()
        sections = list(inputs.get("sections", ["Amaç", "Kapsam", "Sorumluluklar"]))
        deliverable = {
            "doc_type": doc_type,
            "title": title,
            "sections": sections,
            "archive_ready": True,
            "markdown": f"# {title} ({doc_type})\n\n" + "\n".join(f"## {s}\n- Taslak içerik hazırlandı." for s in sections),
        }
    elif mod == "SOFTWARE":
        repo = str(inputs.get("repo", "ai-company-os"))
        deliverable = {
            "repo": repo,
            "title": title,
            "pipeline_stages": ["lint", "typecheck", "unit_tests", "security_scan", "manifest_verify"],
            "release_gate": "QA_AND_H01_REQUIRED",
        }
    elif mod == "MARKETING":
        channel = str(inputs.get("channel", "LinkedIn"))
        audience = str(inputs.get("audience", "B2B SaaS karar vericileri"))
        deliverable = {
            "campaign_title": title,
            "channel": channel,
            "target_audience": audience,
            "milestones": ["Mesaj çerçevesi", "İçerik takvimi", "Dönüşüm ölçümü"],
        }
    elif mod == "SALES":
        account = str(inputs.get("account", "Kurumsal Aday"))
        deal_usd = int(inputs.get("estimated_deal_usd", 12000))
        deliverable = {
            "account": account,
            "proposal_title": title,
            "estimated_deal_usd": deal_usd,
            "stage": "QUALIFIED_PROPOSAL_DRAFT",
            "requires_human_pricing_signoff": True,
        }
    elif mod == "HR":
        role_title = str(inputs.get("role_title", "Backend Mühendisi"))
        competencies = list(inputs.get("competencies", ["Python", "PostgreSQL", "Sistem Tasarımı"]))
        deliverable = {
            "role_title": role_title,
            "plan_title": title,
            "competency_matrix": competencies,
            "interview_stages": ["Teknik ön değerlendirme", "Mimari vaka", "Ekip uyumu"],
        }
    else:  # MANAGEMENT
        kpis = list(inputs.get("kpis", ["Aktif proje sayısı", "Görev tamamlanma oranı", "Bütçe sapması"]))
        deliverable = {
            "brief_title": title,
            "tracked_kpis": kpis,
            "decision_status": "AWAITING_EXECUTIVE_REVIEW",
        }

    artifact_digest = _digest({"tenant_id": tenant_id, "project_id": project_id, "module": mod, "deliverable": deliverable})
    return {
        "module_id": mod,
        "tenant_id": tenant_id,
        "project_id": project_id,
        "title": title,
        "deliverable": deliverable,
        "artifact_digest": artifact_digest,
        "qa_status": "READY_FOR_INDEPENDENT_QA",
        "spend_allowed": False,
        "external_egress": False,
    }
