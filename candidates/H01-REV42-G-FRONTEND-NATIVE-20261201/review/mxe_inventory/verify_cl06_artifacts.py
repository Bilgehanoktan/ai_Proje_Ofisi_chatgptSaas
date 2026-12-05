"""Offline byte verification only. Never installs, starts containers or approves a lock."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha_stream(file):
    h = hashlib.sha256()
    while chunk := file.read(1024 * 1024):
        h.update(chunk)
    return h.hexdigest()


def file_at(root, name):
    require(re.fullmatch(r'[A-Za-z0-9_.-]+', name) and name not in ('.', '..'), 'INVALID_FILENAME')
    p = root / name
    require(p.resolve() == p and p.is_file(), 'MISSING_OR_LINK: ' + name)
    return p


def check_file(root, name, digest, size=None):
    p = file_at(root, name)
    require(re.fullmatch(r'[0-9a-f]{64}', digest), 'INVALID_DIGEST')
    if size is not None:
        require(p.stat().st_size == size, 'SIZE_MISMATCH: ' + name)
    with p.open('rb') as f:
        require(sha_stream(f) == digest, 'HASH_MISMATCH: ' + name)
    return p


def hex_digest(digest):
    require(re.fullmatch(r'sha256:[0-9a-f]{64}', digest), 'INVALID_OCI_DIGEST')
    return digest[7:]


def json_blob(root, digest, size=None):
    h = hex_digest(digest)
    p = check_file(root, h, h, size)
    require(p.stat().st_size <= 4 * 1024 * 1024, 'JSON_TOO_LARGE')
    return json.loads(p.read_bytes())


def verify_image(*args, **kwargs):
    raise ValueError('PG-specific verifier is intentionally unavailable in CL05 adapter')
