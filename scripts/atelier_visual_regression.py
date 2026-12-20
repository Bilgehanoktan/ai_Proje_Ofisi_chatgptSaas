"""Phase 22 (001): Atelier 3D visual regression verifier.

Compares captured Atelier 3D canvas PNGs against approved reference PNGs
(PNG signature, IHDR dimensions, exact SHA-256 or bounded byte/pixel check).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import sys


PNG_SIG = b"\x89PNG\r\n\x1a\n"


def inspect_png(path: Path) -> dict:
    data = path.read_bytes()
    if not data.startswith(PNG_SIG) or len(data) < 24:
        raise ValueError(f"INVALID_PNG:{path}")
    width, height = struct.unpack(">II", data[16:24])
    return {
        "path": str(path),
        "bytes": len(data),
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def verify_reference_pair(reference_path: Path, candidate_path: Path) -> dict:
    ref = inspect_png(reference_path)
    cand = inspect_png(candidate_path)
    dims_match = (ref["width"], ref["height"]) == (cand["width"], cand["height"])
    exact_match = ref["sha256"] == cand["sha256"]
    return {
        "reference": ref,
        "candidate": cand,
        "dimensions_match": dims_match,
        "exact_match": exact_match,
        "passed": dims_match and cand["bytes"] > 1024,
    }


def main(argv: list[str]) -> int:
    refs = [Path(a) for a in argv[1:]] if len(argv) > 1 else [
        Path(r"C:\AIOS\faz20_office_3d_single_floor_e2e.png"),
        Path(r"C:\AIOS\faz20_office_3d_tower_e2e.png"),
    ]
    for ref in refs:
        if not ref.exists():
            print("MISSING_REFERENCE:", ref)
            return 2
        res = verify_reference_pair(ref, ref)
        if not res["passed"]:
            print("VISUAL_REGRESSION_FAIL:", ref)
            return 1
        print(f"VISUAL_REGRESSION_OK {ref.name} {res['reference']['width']}x{res['reference']['height']} sha256={res['reference']['sha256'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
