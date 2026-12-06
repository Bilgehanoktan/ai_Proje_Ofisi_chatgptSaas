#!/usr/bin/env python3
"""CL05 read-only archive-to-tree verifier. No Cargo execution or build approval."""
import argparse
import hashlib
import io
import json
import re
import tarfile
import tomllib
from pathlib import Path, PurePosixPath

LOCK = 'b2904e26fb1636924994e6dcbfc8b97c6f005b52d8b72ac16ba66f4744489195'
PARENT = 'f4d8037642eef9a2744e1bbc775522cb20867ecc7ea35373f1769609d7386e60'
PRE = '06e2346691a94edd404e9113f10c4f6c603b1f27971d083eba53aa847a22f642'
POST = 'ba5b844b84bf78277ba540c9fe986b44db307f1b2490d276ae49031dd675a609'
REGISTRY = 'registry+https://github.com/rust-lang/crates.io-index'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink: ' + str(path))
    return path


def read(path, digest=None):
    require(safe(path).is_file(), 'missing file: ' + str(path))
    data = path.read_bytes()
    require(digest is None or sha(data) == digest, 'hash mismatch: ' + str(path))
    return data


def archive_rows(path, digest, root):
    raw = read(path, digest)
    rows, seen = {}, set()
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
        total = 0
        for member in tf:
            p = PurePosixPath(member.name)
            require(p.parts and p.parts[0] == root and not p.is_absolute()
                    and '..' not in p.parts and '\\' not in member.name, 'archive path')
            require(p not in seen and (member.isfile() or member.isdir()), 'archive member')
            seen.add(p)
            if member.isdir():
                continue
            require(len(p.parts) > 1, 'archive root file')
            total += member.size
            require(total <= 250_000_000 and len(seen) <= 50_000, 'archive limit')
            with tf.extractfile(member) as f:
                rows['/'.join(p.parts[1:])] = sha(f.read())
    require('Cargo.toml' in rows and '.cargo-checksum.json' not in rows, 'archive metadata')
    return rows


def tree_rows(root):
    require(safe(root).is_dir(), 'missing tree')
    rows = {}
    for p in root.rglob('*'):
        safe(p)
        if p.is_dir():
            continue
        require(p.is_file(), 'nonregular tree member')
        rows[p.relative_to(root).as_posix()] = sha(read(p))
    return rows


def verify_package(archive, digest, root, name, parent=False):
    expected = archive_rows(archive, digest, name)
    actual = tree_rows(root)
    if parent:
        require(expected['Cargo.toml'] == PRE and actual.get('Cargo.toml') == POST,
                'parent override manifest mismatch')
        expected['Cargo.toml'] = POST
    checksum = actual.pop('.cargo-checksum.json', None)
    if checksum is not None:
        meta = json.loads(read(root / '.cargo-checksum.json'))
        require(meta.get('package') == digest and meta.get('files') == expected,
                'vendor checksum metadata mismatch')
        require(not parent, 'modified parent must be a separate path source')
    elif not parent:
        raise ValueError('missing vendor checksum metadata')
    require(actual == expected, 'archive/tree difference: ' + name)
    return {'archive_sha256': digest, 'files': actual, 'checksum_file_sha256': checksum}


def verify(lock, archives, vendor, parent):
    rows = tomllib.loads(read(lock, LOCK).decode())['package']
    require(len(rows) == 411, 'wrong lock size')
    registry, local = {}, set()
    for row in rows:
        key = row['name'] + '-' + row['version']
        require(re.fullmatch(r'[A-Za-z0-9_.+~-]+', key), 'bad package identity')
        require(key not in registry and key not in local, 'duplicate package')
        if 'source' not in row:
            require('checksum' not in row, 'unexpected local checksum')
            local.add(key)
        else:
            require(row['source'] == REGISTRY and re.fullmatch('[0-9a-f]{64}', row['checksum']), 'unknown source')
            registry[key] = row['checksum']
    require(local == {'cargo-0.100.0', 'cargo-c-0.10.26+cargo-0.100.0'} and len(registry) == 409,
            'unexpected local source')
    require(safe(vendor).is_dir() and {p.name for p in vendor.iterdir()} == set(registry), 'vendor identities differ')
    report = {k: verify_package(archives / (k + '.crate'), v, vendor / k, k)
              for k, v in sorted(registry.items())}
    report['cargo-0.100.0'] = verify_package(archives / 'cargo-0.100.0.crate', PARENT, parent, 'cargo-0.100.0', True)
    return {'classification': 'ARCHIVE_TREE_MATCH_ONLY', 'lock_sha256': LOCK,
            'packages': report, 'build': False, 'install': False}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('lock', 'archives', 'vendor', 'parent'):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    try:
        print(json.dumps(verify(*(v.absolute() for v in (a.lock, a.archives, a.vendor, a.parent))), sort_keys=True))
    except (ValueError, OSError, KeyError, tarfile.TarError) as exc:
        p.exit(2, 'CL05_TREE_HOLD: ' + str(exc) + '\n')
