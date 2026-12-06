#!/usr/bin/env python3
"""Stage only the six reviewed Expat patches; never install or build."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

UPSTREAM = '0b873b8e526fafc41840a4007c123213febf04ea'
RECIPE = {'build.sh': 'b10ea5320d61fdddebadad48ff8c6d92ff8dabc8',
          'container/Dockerfile': 'f43bec7e043a04136195f29e3ab4bafc7c00a765',
          'build/overrides.mk': '0517bde8195d28e33866dcda0bc77cfaeb9fae0d'}
ARCHIVE_SHA = '61e7614b602201c28a189dafee78f5bceaee192bbde46a930752ff09cf5542fa'
PATCHES = {
    'expat-1-security.patch': 'c76db71b18be276cc4152317b106f39b836d01f166779f071042c58cd9c41f5b',
    'expat-2-entropy.patch': '1527e366408b7a911f25ebda88768a40420277add090da64b17a788d13bf27f4',
    'expat-3-default-attribute-index.patch': 'f2bb2e042dea27bca4abe1c7422a483ffc9d1ca89a505d41ee95f5c41e630e08',
    'expat-4-default-attribute-regression.patch': 'c467b1a0e64d0fd57a7ce3695314082cf025b121d78a80c2b5430db9bbd3412c',
    'expat-5-cdata-entity-suspension.patch': '51c24da17110fdd736ca059d54b3689bce424202cd68c961587bc4b48e36dbce',
    'expat-6-cdata-entity-regression.patch': '265096e6c175fb6e09de5dfee768fdbe691f8beb0920a92c0e38f7f4481f27e7',
}

def regular(path):
    if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f'nonregular or symlink: {path}')
    return path.read_bytes()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

def stage(root, source, archive):
    root, source, archive = map(lambda p: Path(p).absolute(), (root, source, archive))
    if (Path(git(root, 'rev-parse', '--show-toplevel')).resolve() != root.resolve()
            or git(root, 'rev-parse', 'HEAD') != UPSTREAM
            or git(root, 'status', '--porcelain', '--untracked-files=all')):
        raise ValueError('checkout not exact and clean')
    for name, pin in RECIPE.items():
        data = regular(root / name)
        blob = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
        if blob != pin:
            raise ValueError(f'recipe blob mismatch: {name}')
    if archive.name != 'expat-2.11.0.tar.xz' or sha(regular(archive)) != ARCHIVE_SHA:
        raise ValueError('Expat archive mismatch')
    dest = root / 'build' / 'patches'
    if not dest.is_dir() or any(p.is_symlink() for p in (dest, *dest.parents)):
        raise ValueError('unsafe patch destination')
    if list(dest.glob('expat-*.patch')):
        raise ValueError('existing Expat patch set; use a fresh checkout')
    inputs = {name: regular(source / name) for name in PATCHES}
    if any(sha(data) != PATCHES[name] for name, data in inputs.items()):
        raise ValueError('patch SHA256 mismatch')
    created = []
    try:
        for name, data in sorted(inputs.items()):
            target = dest / name
            with target.open('xb') as stream:
                created.append(target)
                stream.write(data)
        if sorted(p.name for p in dest.glob('expat-*.patch')) != sorted(PATCHES):
            raise ValueError('unexpected patch set')
        if any(sha(regular(dest / name)) != pin for name, pin in PATCHES.items()):
            raise ValueError('staged patch SHA256 mismatch')
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return {'classification': 'PATCH_STAGE_ONLY_NOT_BUILD_APPROVAL', 'upstream': UPSTREAM,
            'archive_sha256': ARCHIVE_SHA, 'recipe_blobs': RECIPE,
            'patches': PATCHES, 'build': 'NOT_RUN'}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('patch_directory', type=Path)
    parser.add_argument('expat_archive', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args.checkout, args.patch_directory, args.expat_archive), indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f'CL05_PATCH_STAGE_HOLD: {exc}\n')

if __name__ == '__main__':
    main()
