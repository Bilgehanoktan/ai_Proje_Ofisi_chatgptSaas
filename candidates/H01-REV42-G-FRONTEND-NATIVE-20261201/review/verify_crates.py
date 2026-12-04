#!/usr/bin/env python3
"""CL-05 read-only archive gate; no extraction, network, installation or build."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import tomllib

PINS = {
    "url": ("2.5.9", "f00cd2407bb42c0ef17be88d4cf020f5cceffd121665bac9b8b9493a369b3b1a", "MIT OR Apache-2.0", {"LICENSE-APACHE": "965b606f331b51d566b46025f9ff311a7aad0c12", "LICENSE-MIT": "76219eb72e8524f15c21ec93b9b2592da49b5460"}),
    "form_urlencoded": ("1.2.3", "afa489199eaffb1211795df1c6236ce1ad0d41a6fa45250add73e3b02420f06e", "MIT OR Apache-2.0", {"LICENSE-APACHE": "16fe87b06e802f094b3fbb0894b137bca2b16ef1", "LICENSE-MIT": "24de6b418eaff2dd4483d3727fd11268eab2f9f7"}),
    "rustix": ("1.1.6", "e5e76742e5294153d4dde1207dbec5bdd81eef6fabdc0d2118babadabfd858aa", "Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT", {"LICENSE-APACHE": "16fe87b06e802f094b3fbb0894b137bca2b16ef1", "LICENSE-MIT": "31aa79387f27e730e33d871925e152e35e428031", "LICENSE-Apache-2.0_WITH_LLVM-exception": "f9d81955f4bcb8f96a025e2ecc46f39ec536d465"}),
}
MAX_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 20000


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def inspect_archive(path, name, pin):
    version, expected, license_expr, licenses = pin
    root = f"{name}-{version}"
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing or symlink archive")
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("archive SHA256 or size mismatch")
    wanted = {f"{root}/{n}" for n in ("Cargo.toml", *licenses)}
    found, seen, total = {}, set(), 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for m in archive:
            p = PurePosixPath(m.name)
            if (p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != root
                    or "\\" in m.name or m.name != str(p) or m.name in seen
                    or not (m.isfile() or m.isdir())):
                raise ValueError("unexpected archive path, type or duplicate")
            seen.add(m.name)
            total += m.size
            if len(seen) > MAX_MEMBERS or total > MAX_BYTES:
                raise ValueError("archive expansion limit")
            if m.name in wanted:
                if not m.isfile():
                    raise ValueError("required entry not regular file")
                found[m.name] = archive.extractfile(m).read()
    if set(found) != wanted:
        raise ValueError("required manifest or license missing")
    manifest = tomllib.loads(found[f"{root}/Cargo.toml"].decode("utf-8"))["package"]
    if (manifest.get("name"), manifest.get("version"), manifest.get("license")) != (name, version, license_expr):
        raise ValueError("package identity or license mismatch")
    actual = {n: git_blob(found[f"{root}/{n}"]) for n in licenses}
    if actual != licenses:
        raise ValueError("license bytes differ from pinned upstream blobs")
    return {"name": name, "version": version, "sha256": expected, "license": license_expr, "license_blobs": actual, "members": len(seen), "status": "PASS_ARCHIVE_AND_LICENSE_BYTES"}


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_crates.py DIRECTORY")
    root = Path(sys.argv[1])
    results = []
    for name, pin in PINS.items():
        try:
            results.append(inspect_archive(root / f"{name}-{pin[0]}.crate", name, pin))
        except (OSError, ValueError, KeyError, tarfile.TarError) as exc:
            results.append({"name": name, "version": pin[0], "status": "HOLD", "reason": str(exc)})
    print(json.dumps({"scope": "three pinned archives only; not full license, SBOM, resolver or build approval", "results": results}, indent=2))
    return 0 if all(r["status"] == "PASS_ARCHIVE_AND_LICENSE_BYTES" for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
