"""ENT-01 source acquisition only. No extraction, build, install or approval."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request
from urllib.parse import urlparse

PINS = {
    "openssl-4.0.4.tar.gz": (
        "https://github.com/openssl/openssl/releases/download/openssl-4.0.4/openssl-4.0.4.tar.gz",
        "88224ea8adb1e1802465e2c9095decc7ab8b44b55b9bcf734745bfc2acfa4cd2"),
    "openssl-4.0.4.tar.gz.asc": (
        "https://github.com/openssl/openssl/releases/download/openssl-4.0.4/openssl-4.0.4.tar.gz.asc",
        "57c81c6fa2ad8613c367bf6b76111e5e3d1131ac0242b71e85b6cc621082ec7d"),
    "cryptography-50.0.2.tar.gz": (
        "https://files.pythonhosted.org/packages/9d/af/182eb91b0df3fe75c4d9f26fe70684569566745f6ba7e5c9c73a862c5252/cryptography-50.0.2.tar.gz",
        "7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5"),
}
ALLOWED = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com", "files.pythonhosted.org"}

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED:
            raise ValueError("UNAPPROVED_REDIRECT")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New, nonexistent evidence folder")
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {"classification": "SOURCE_ACQUISITION_ONLY_DO_NOT_INSTALL", "status": "BLOCKED", "files": {}, "tool_paths": {n: shutil.which(n) for n in ("rustc", "cargo", "cl", "nmake", "perl", "nasm", "gpg")}, "python": sys.version, "pgp_verification": "NOT_RUN", "build": "NOT_RUN", "security_approval": "HOLD"}
    opener = urllib.request.build_opener(SafeRedirect())
    part = None
    try:
        for name, (url, expected) in PINS.items():
            part = root / (name + ".part")
            h, size = hashlib.sha256(), 0
            with opener.open(url, timeout=60) as response, part.open("xb") as out:
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > 100 * 1024 * 1024:
                        raise ValueError("DOWNLOAD_SIZE_LIMIT")
                    h.update(chunk)
                    out.write(chunk)
            if h.hexdigest() != expected:
                raise ValueError("SHA256_MISMATCH:" + name)
            part.rename(root / name)
            part = None
            report["files"][name] = {"status": "PASS_BYTES_ONLY", "sha256": expected, "bytes": size}
        report["status"] = "PASS_SOURCE_BYTES_ONLY"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        if part is not None and part.exists():
            part.unlink()
    finally:
        (root / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS_SOURCE_BYTES_ONLY" else 2


if __name__ == "__main__":
    sys.exit(main())
