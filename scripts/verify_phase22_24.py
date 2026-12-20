"""Verify source pins and run synthetic backend tests in a project-local temp dir."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile

product = Path(__file__).resolve().parents[1] / "product"
backend = product / "ai-company-os-backend"
manifest = json.loads((product / "SOURCE_MANIFEST.json").read_bytes())
files = manifest["files"]
if len(files) != manifest["file_count"]:
    raise SystemExit("Manifest count mismatch")
for name, pin in files.items():
    data = (product / name).read_bytes()
    if len(data) != pin["bytes"] or hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise SystemExit("Manifest mismatch: " + name)
print("MATCH", len(files), flush=True)
with tempfile.TemporaryDirectory(dir=backend) as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp, NODE_DISABLE_COMPILE_CACHE="1")
    result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                            cwd=backend, env=env)
    sys.exit(result.returncode)
