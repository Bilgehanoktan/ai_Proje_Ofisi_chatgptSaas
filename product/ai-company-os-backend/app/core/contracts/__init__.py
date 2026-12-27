"""Contract namespace registry & KS/NS collision guard."""
from .ks_ns_registry import (
    ContractCollisionError,
    ContractPin,
    KS_NS_CONTRACTS,
    resolve_contract,
    verify_pinned_schemas_on_disk,
)

__all__ = [
    "ContractCollisionError",
    "ContractPin",
    "KS_NS_CONTRACTS",
    "resolve_contract",
    "verify_pinned_schemas_on_disk",
]
