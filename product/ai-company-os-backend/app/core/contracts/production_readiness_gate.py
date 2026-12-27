"""Öncelik 3: Canlıya Geçiş Hazırlık Kapısı (16 Sahip İmzası + Dış Witness/KMS Kanıt Defteri).

`docs/EXTERNAL_WITNESS_KMS_MIMARISI.md` Bölüm 6 kriterlerini ve `ks_ns_registry.py`
içindeki 16 kanonik sözleşmeyi (`KS-C1..C8`, `NS-C1..C8`) fail-closed yönetir:
  - Varsayılan durum her zaman `production_grant=False`, `external_custody_verified=False`,
    `verdict="HOLD_PRE_PRODUCTION"` ve 16/16 `OWNER_PENDING_HOLD` şeklindedir.
  - Her sahip imzası ve dış Witness/KMS tatbikat kanıtı 64 haneli SHA-256 özeti zorunlu kılar.
  - H01 final onayı, 16/16 sahip imzası ve 4/4 dış Witness/KMS kanıtı tamamlanmadan
    `READINESS_PREREQUISITES_INCOMPLETE_HOLD` ile reddedilir.
  - Herhangi bir sahip imzası geri çekilirse H01 final onayı otomatik sıfırlanır ve
    `production_grant` anında `False` olur.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

_IDENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{1,127}$")
_SHA256_RE = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")

CANONICAL_CONTRACT_PINS: tuple[str, ...] = (
    "KS-C1", "KS-C2", "KS-C3", "KS-C4", "KS-C5", "KS-C6", "KS-C7", "KS-C8",
    "NS-C1", "NS-C2", "NS-C3", "NS-C4", "NS-C5", "NS-C6", "NS-C7", "NS-C8",
)

EXTERNAL_WITNESS_CRITERIA: dict[str, str] = {
    "separate_admin_domain": "Dış Witness servisi uygulama ve PG16 ile ayrı yönetim hesabı / ayrı hata alanında çalışıyor.",
    "non_exportable_kms_rotation": "İmzalama anahtarı non-exportable KMS/HSM üzerinde tutuluyor ve key_sha rotasyon testi geçti.",
    "live_restore_replay_drill": "Gerçek yedekten dönüş (restore replay) tatbikatı canlıda GUARD_RESTORE_REPLAY_DETECTED üretti.",
    "witness_outage_fail_closed": "Witness kesintisi sırasında sistemin fail-closed (GUARD_RECOVERY_READ_ONLY) kaldığı doğrulandı.",
}


class ReadinessGateError(ValueError):
    """Fail-closed error raised on invalid input or premature production grant attempts."""

    def __init__(self, code: str, decision: str = "DENY", detail: str = "") -> None:
        self.code = code
        self.decision = decision
        self.detail = detail
        msg = f"{code}:{detail}" if detail else code
        super().__init__(msg)


def _require_ident(value: Any, field_name: str) -> str:
    if type(value) is not str or not _IDENT_RE.fullmatch(value.strip()):
        raise ReadinessGateError("READINESS_INVALID_INPUT_DENY", detail=field_name)
    return value.strip()


def _require_sha256(value: Any, field_name: str = "evidence_sha256") -> str:
    if type(value) is not str:
        raise ReadinessGateError("READINESS_INVALID_SHA256_DENY", detail=field_name)
    m = _SHA256_RE.fullmatch(value.strip())
    if not m:
        raise ReadinessGateError("READINESS_INVALID_SHA256_DENY", detail=field_name)
    return m.group(1).lower()


@dataclass
class OwnerSignoffRecord:
    pin: str
    status: str = "OWNER_PENDING_HOLD"
    owner_principal_id: str = ""
    evidence_sha256: str = ""
    note: str = ""
    signed_at_epoch: int | None = None


@dataclass
class WitnessCriterionProof:
    criterion_id: str
    description: str
    verified: bool = False
    verifier_principal_id: str = ""
    witness_domain_id: str = ""
    evidence_sha256: str = ""
    note: str = ""
    verified_at_epoch: int | None = None


@dataclass(frozen=True)
class H01FinalSignoff:
    h01_principal_id: str
    evidence_sha256: str
    note: str
    signed_at_epoch: int


class ProductionReadinessGate:
    """Thread-safe, fail-closed production grant ledger for 16 contract signoffs + external Witness/KMS proofs."""

    def __init__(
        self,
        *,
        storage_path: str | Path | None = None,
        contract_pins: tuple[str, ...] = CANONICAL_CONTRACT_PINS,
    ) -> None:
        if len(contract_pins) != 16:
            raise ReadinessGateError("READINESS_REGISTRY_INCOMPLETE_DENY", detail=f"expected=16 actual={len(contract_pins)}")
        self._lock = threading.RLock()
        self._storage_path = Path(storage_path) if storage_path is not None else None
        self._pins = tuple(contract_pins)
        self._signoffs: dict[str, OwnerSignoffRecord] = {
            pin: OwnerSignoffRecord(pin=pin) for pin in self._pins
        }
        self._witness_proofs: dict[str, WitnessCriterionProof] = {
            cid: WitnessCriterionProof(criterion_id=cid, description=desc)
            for cid, desc in EXTERNAL_WITNESS_CRITERIA.items()
        }
        self._h01_final: H01FinalSignoff | None = None
        if self._storage_path is not None and self._storage_path.exists():
            self._load_from_disk()

    def record_owner_signoff(
        self,
        *,
        pin: str,
        owner_principal_id: str,
        evidence_sha256: str,
        note: str = "",
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        norm_pin = str(pin or "").strip().upper()
        if norm_pin not in self._signoffs:
            raise ReadinessGateError("READINESS_UNKNOWN_CONTRACT_DENY", detail=norm_pin)
        owner = _require_ident(owner_principal_id, "owner_principal_id")
        sha = _require_sha256(evidence_sha256)
        now = int(now_epoch if now_epoch is not None else time.time())
        with self._lock:
            rec = OwnerSignoffRecord(
                pin=norm_pin,
                status="APPROVED",
                owner_principal_id=owner,
                evidence_sha256=sha,
                note=str(note or "").strip()[:300],
                signed_at_epoch=now,
            )
            self._signoffs[norm_pin] = rec
            self._persist_unlocked()
            return asdict(rec)

    def revoke_owner_signoff(self, *, pin: str, reason: str = "") -> dict[str, Any]:
        norm_pin = str(pin or "").strip().upper()
        if norm_pin not in self._signoffs:
            raise ReadinessGateError("READINESS_UNKNOWN_CONTRACT_DENY", detail=norm_pin)
        with self._lock:
            rec = OwnerSignoffRecord(
                pin=norm_pin,
                status="OWNER_PENDING_HOLD",
                note=str(reason or "").strip()[:300],
            )
            self._signoffs[norm_pin] = rec
            # Revoking any owner signoff invalidates H01 final production grant
            self._h01_final = None
            self._persist_unlocked()
            return asdict(rec)

    def record_witness_proof(
        self,
        *,
        criterion_id: str,
        verifier_principal_id: str,
        witness_domain_id: str,
        evidence_sha256: str,
        note: str = "",
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        cid = str(criterion_id or "").strip().lower()
        if cid not in self._witness_proofs:
            raise ReadinessGateError("READINESS_UNKNOWN_CRITERION_DENY", detail=cid)
        verifier = _require_ident(verifier_principal_id, "verifier_principal_id")
        domain = _require_ident(witness_domain_id, "witness_domain_id")
        sha = _require_sha256(evidence_sha256)
        now = int(now_epoch if now_epoch is not None else time.time())
        with self._lock:
            proof = WitnessCriterionProof(
                criterion_id=cid,
                description=EXTERNAL_WITNESS_CRITERIA[cid],
                verified=True,
                verifier_principal_id=verifier,
                witness_domain_id=domain,
                evidence_sha256=sha,
                note=str(note or "").strip()[:300],
                verified_at_epoch=now,
            )
            self._witness_proofs[cid] = proof
            self._persist_unlocked()
            return asdict(proof)

    def record_h01_final_signoff(
        self,
        *,
        h01_principal_id: str,
        evidence_sha256: str,
        note: str = "",
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        h01 = _require_ident(h01_principal_id, "h01_principal_id")
        sha = _require_sha256(evidence_sha256)
        now = int(now_epoch if now_epoch is not None else time.time())
        with self._lock:
            owners_ok = all(
                r.status == "APPROVED" and bool(r.evidence_sha256)
                for r in self._signoffs.values()
            )
            witness_ok = all(
                p.verified and bool(p.evidence_sha256)
                for p in self._witness_proofs.values()
            )
            if not (owners_ok and witness_ok):
                raise ReadinessGateError(
                    "READINESS_PREREQUISITES_INCOMPLETE_HOLD",
                    decision="HOLD",
                    detail="all_16_owners_and_4_witness_proofs_required",
                )
            self._h01_final = H01FinalSignoff(
                h01_principal_id=h01,
                evidence_sha256=sha,
                note=str(note or "").strip()[:300],
                signed_at_epoch=now,
            )
            self._persist_unlocked()
            return asdict(self._h01_final)

    def evaluate_gate(self) -> dict[str, Any]:
        with self._lock:
            owner_list = [asdict(self._signoffs[pin]) for pin in self._pins]
            witness_list = [asdict(self._witness_proofs[cid]) for cid in EXTERNAL_WITNESS_CRITERIA]
            approved_owners = sum(
                1 for r in self._signoffs.values() if r.status == "APPROVED" and bool(r.evidence_sha256)
            )
            verified_witness = sum(
                1 for p in self._witness_proofs.values() if p.verified and bool(p.evidence_sha256)
            )
            all_16 = approved_owners == 16
            custody_ok = verified_witness == len(EXTERNAL_WITNESS_CRITERIA)
            h01_ok = self._h01_final is not None and all_16 and custody_ok
            grant = bool(all_16 and custody_ok and h01_ok)

            blockers: list[str] = []
            if not all_16:
                blockers.append(f"OWNER_SIGNOFFS_PENDING:{16 - approved_owners}/16")
            if not custody_ok:
                blockers.append(
                    f"EXTERNAL_WITNESS_KMS_PENDING:{len(EXTERNAL_WITNESS_CRITERIA) - verified_witness}/{len(EXTERNAL_WITNESS_CRITERIA)}"
                )
            if not h01_ok:
                blockers.append("H01_FINAL_SIGNOFF_PENDING")

            return {
                "verdict": "PRODUCTION_GRANT_READY" if grant else "HOLD_PRE_PRODUCTION",
                "production_grant": grant,
                "external_custody_verified": custody_ok,
                "all_16_owners_approved": all_16,
                "h01_final_approved": h01_ok,
                "owner_signoffs_approved": approved_owners,
                "owner_signoffs_total": 16,
                "witness_criteria_verified": verified_witness,
                "witness_criteria_total": len(EXTERNAL_WITNESS_CRITERIA),
                "blocking_reasons": blockers,
                "owner_signoffs": owner_list,
                "witness_proofs": witness_list,
                "h01_final_signoff": asdict(self._h01_final) if self._h01_final else None,
            }

    def _persist_unlocked(self) -> None:
        if self._storage_path is None:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "signoffs": [asdict(self._signoffs[pin]) for pin in self._pins],
            "witness_proofs": [asdict(self._witness_proofs[cid]) for cid in EXTERNAL_WITNESS_CRITERIA],
            "h01_final": asdict(self._h01_final) if self._h01_final else None,
        }
        tmp_path = self._storage_path.with_suffix(self._storage_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._storage_path)

    def _load_from_disk(self) -> None:
        raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
        for item in raw.get("signoffs", []):
            pin = str(item.get("pin", "")).upper()
            if pin in self._signoffs:
                self._signoffs[pin] = OwnerSignoffRecord(**item)
        for item in raw.get("witness_proofs", []):
            cid = str(item.get("criterion_id", "")).lower()
            if cid in self._witness_proofs:
                self._witness_proofs[cid] = WitnessCriterionProof(**item)
        h01 = raw.get("h01_final")
        if isinstance(h01, dict):
            self._h01_final = H01FinalSignoff(**h01)
