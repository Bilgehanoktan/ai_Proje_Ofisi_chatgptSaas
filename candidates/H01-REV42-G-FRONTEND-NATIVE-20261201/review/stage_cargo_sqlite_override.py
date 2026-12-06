#!/usr/bin/env python3
"""Prepare a review-only Cargo parent override from exact archives; no Cargo execution."""
import argparse
import hashlib
import json
import re
import shutil
import tarfile
import tempfile
import tomllib
from pathlib import Path, PurePosixPath

PARENT = 'f4d8037642eef9a2744e1bbc775522cb20867ecc7ea35373f1769609d7386e60'
MANIFEST = '06e2346691a94edd404e9113f10c4f6c603b1f27971d083eba53aa847a22f642'
ORIGINAL = '76a35d8346086b25a77e73ef80443c8dcd9f801b31ed427d7e1921f1188b9cd7'
ROOT = 'dee660cf1d820ef550ad754017c09793e05993c709c4530a0d21e7db7a1bdcd2'
ROOT_MANIFEST = '22e6e2cc34cb15394889be298f9b54034ae221b20ac3d9c60a2a52ec96667b88'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, pin):
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)), 'unsafe input')
    data = path.read_bytes()
    require(sha(data) == pin, 'input hash mismatch: ' + path.name)
    return data


def extract(archive, pin, dest):
    import io
    data = read(archive, pin)
    seen, roots = set(), set()
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tf:
        members = tf.getmembers()
        require(sum(m.size for m in members) <= 200_000_000 and len(members) <= 30_000, 'archive limits')
        for m in members:
            p = PurePosixPath(m.name)
            require(not p.is_absolute() and '..' not in p.parts and p.parts and '\\' not in m.name,
                    'unsafe member path')
            require(m.isfile() or m.isdir(), 'nonregular member')
            require(p not in seen, 'duplicate member')
            seen.add(p)
            roots.add(p.parts[0])
        require(len(roots) == 1, 'unexpected archive roots')
        root = next(iter(roots))
        for m in members:
            p = PurePosixPath(m.name)
            if len(p.parts) == 1:
                require(m.isdir(), 'archive root must be directory')
                continue
            target = dest.joinpath(*p.parts[1:])
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tf.extractfile(m) as src, target.open('xb') as out:
                    shutil.copyfileobj(src, out)
                target.chmod(0o755 if m.mode & 0o111 else 0o644)
    return root


def parent_manifest(raw):
    before = tomllib.loads(raw.decode())
    dep = before['dependencies']['rusqlite']
    require(before['package']['name'] == 'cargo' and before['package']['version'] == '0.100.0', 'parent identity')
    require(dep['version'] == '0.40.0' and dep['features'] == ['bundled', 'fallible_uint'], 'parent features')
    pattern = rb'(?m)(^\[dependencies\.rusqlite\]\r?\n(?:(?!\[)[^\n]*\n)*?version\s*=\s*")0\.40\.0("[^\n]*$)'
    result, n = re.subn(pattern, rb'\g<1>=0.41.0\2', raw)
    require(n == 1, 'unexpected normalized manifest layout')
    dep['version'] = '=0.41.0'
    require(tomllib.loads(result.decode()) == before, 'unintended manifest delta')
    return result


def root_manifest(raw):
    before = tomllib.loads(raw.decode())
    require(before['package']['name'] == 'cargo-c' and before['package']['version'] == '0.10.26+cargo-0.100.0', 'root identity')
    require(before['dependencies']['cargo'] == '0.100.0' and 'patch' not in before, 'unexpected root manifest')
    result = raw.rstrip() + b'\n\n[patch.crates-io]\ncargo = { path = "../cargo-parent" }\n'
    before['patch'] = {'crates-io': {'cargo': {'path': '../cargo-parent'}}}
    require(tomllib.loads(result.decode()) == before, 'unintended root manifest delta')
    return result


def stage(parent, root, output):
    require(not output.exists() and not output.is_symlink(), 'output already exists')
    require(output.parent.is_dir() and not any(p.is_symlink() for p in (output.parent, *output.parent.parents)), 'unsafe output parent')
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='cl05-') as tmp:
        work = Path(tmp) / 'candidate'
        p, c = work / 'cargo-parent', work / 'cargo-c'
        extract(parent, PARENT, p)
        extract(root, ROOT, c)
        read(p / 'Cargo.toml.orig', ORIGINAL)
        parent_new = parent_manifest(read(p / 'Cargo.toml', MANIFEST))
        root_new = root_manifest(read(c / 'Cargo.toml', ROOT_MANIFEST))
        (p / 'Cargo.toml').write_bytes(parent_new)
        (c / 'Cargo.toml').write_bytes(root_new)
        report = {'classification': 'REVIEW_ONLY_NOT_APPROVED', 'parent_archive_sha256': PARENT,
                  'root_archive_sha256': ROOT, 'parent_manifest_sha256': sha(parent_new),
                  'root_manifest_sha256': sha(root_new), 'rusqlite': '=0.41.0',
                  'features': ['bundled', 'fallible_uint'], 'cargo_resolver': 'NOT_RUN',
                  'install': False, 'build': False}
        (work / 'REVIEW.json').write_text(json.dumps(report, indent=2) + '\n')
        require(not output.exists(), 'output appeared')
        work.rename(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('parent', 'root', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(stage(*(p.absolute() for p in (args.parent, args.root, args.output))), indent=2))
    except (ValueError, OSError, KeyError, tarfile.TarError) as exc:
        parser.exit(2, 'CL05_OVERRIDE_HOLD: ' + str(exc) + '\n')
