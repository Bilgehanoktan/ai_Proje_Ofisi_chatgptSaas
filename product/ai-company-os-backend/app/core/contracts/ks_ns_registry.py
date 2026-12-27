"""KS-C1..C8 vs NS-C1..C8 Contract Namespace Registry & Fail-Closed Collision Guard.

Prevents silent aliasing between the 8 historical Shared Kernel contracts (`KS-C1..C8`,
`urn:aicos:a0:v95:contract:*`) and the 8 DOC-SPEC-0099 contracts (`NS-C1..C8`,
`urn:aicos:doc-spec-0099:C*-*`). Bare `C1..C8` labels or cross-namespace mismatches
always raise `ContractCollisionError("ERR_SCHEMA_ID_COLLISION")`.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re


class ContractCollisionError(ValueError):
    def __init__(self, code: str = "ERR_SCHEMA_ID_COLLISION", detail: str = "") -> None:
        super().__init__(f"{code}:{detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.decision = "HOLD"


@dataclass(frozen=True)
class ContractPin:
    pin: str
    namespace: str
    slot: str
    contract_name: str
    historical_id: str
    canonical_uri: str
    source_path: str
    sha256: str
    faz20_backend_module: str
    owner_signed: bool = False


_BARE_SLOT_RE = re.compile(r"^c[1-8]$", re.IGNORECASE)


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def _load_registry_pins(repo_root: Path | None = None) -> tuple[ContractPin, ...]:
    root = repo_root or _default_repo_root()
    registry_path = root / "contracts" / "registry" / "KS_NS_COLLISION_RESOLUTION_V1.json"
    raw = json.loads(registry_path.read_text(encoding="utf-8"))
    pins: list[ContractPin] = []
    for item in raw["contracts"]:
        pins.append(
            ContractPin(
                pin=str(item["pin"]),
                namespace=str(item["namespace"]),
                slot=str(item["slot"]),
                contract_name=str(item["contract_name"]),
                historical_id=str(item["historical_id"]),
                canonical_uri=str(item["canonical_uri"]),
                source_path=str(item["source_path"]),
                sha256=str(item["sha256"]),
                faz20_backend_module=str(item["faz20_backend_module"]),
                owner_signed=bool(item.get("owner_signed", False)),
            )
        )
    if len(pins) != 16:
        raise ContractCollisionError("ERR_SCHEMA_REGISTRY_INCOMPLETE", f"expected=16 actual={len(pins)}")
    return tuple(pins)


KS_NS_CONTRACTS: tuple[ContractPin, ...] = _load_registry_pins()

_INDEX: dict[str, ContractPin] = {}
for _p in KS_NS_CONTRACTS:
    for _key in (_p.pin.lower(), _p.historical_id.lower(), _p.canonical_uri.lower()):
        if _key in _INDEX:
            raise ContractCollisionError("ERR_SCHEMA_ID_COLLISION", f"duplicate_key={_key}")
        _INDEX[_key] = _p


def resolve_contract(
    identifier: str,
    *,
    expected_namespace: str | None = None,
    expected_contract_name: str | None = None,
) -> ContractPin:
    """Resolve an explicit KS/NS pin, historical $id, or canonical URI without silent aliasing."""
    if type(identifier) is not str or not identifier.strip():
        raise ContractCollisionError("ERR_SCHEMA_ID_COLLISION", "empty_identifier")
    key = identifier.strip()
    if _BARE_SLOT_RE.fullmatch(key):
        raise ContractCollisionError("ERR_SCHEMA_ID_COLLISION", f"ambiguous_bare_slot:{key}")
    pin = _INDEX.get(key.lower())
    if pin is None:
        raise ContractCollisionError("ERR_SCHEMA_ID_COLLISION", f"unknown_contract:{key}")
    if expected_namespace is not None and pin.namespace != expected_namespace.strip().lower():
        raise ContractCollisionError(
            "ERR_SCHEMA_ID_COLLISION",
            f"namespace_mismatch:expected={expected_namespace},actual={pin.namespace}",
        )
    if expected_contract_name is not None and pin.contract_name != expected_contract_name.strip():
        raise ContractCollisionError(
            "ERR_SCHEMA_ID_COLLISION",
            f"contract_name_mismatch:expected={expected_contract_name},actual={pin.contract_name}",
        )
    return pin


def verify_pinned_schemas_on_disk(repo_root: Path | None = None) -> dict[str, object]:
    """Verify all 16 KS/NS recovered JSON schema files match their pinned SHA-256 digests."""
    root = repo_root or _default_repo_root()
    mismatches: list[dict[str, str]] = []
    verified = 0
    for pin in KS_NS_CONTRACTS:
        file_path = root / pin.source_path
        if not file_path.is_file():
            mismatches.append({"pin": pin.pin, "reason": "FILE_MISSING", "path": pin.source_path})
            continue
        actual_sha = hashlib.sha256(file_path.read_bytes()).hexdigest()
        if actual_sha != pin.sha256:
            mismatches.append(
                {
                    "pin": pin.pin,
                    "reason": "SHA256_MISMATCH",
                    "expected": pin.sha256,
                    "actual": actual_sha,
                }
            )
            continue
        verified += 1
    return {
        "total": len(KS_NS_CONTRACTS),
        "verified": verified,
        "all_verified": verified == len(KS_NS_CONTRACTS) and not mismatches,
        "mismatches": mismatches,
    }
