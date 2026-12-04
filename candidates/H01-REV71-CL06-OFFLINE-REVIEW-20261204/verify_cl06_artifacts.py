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


def verify_image(root, image, report):
    idx = json_blob(root, image['index'])
    require(idx['schemaVersion'] == 2, 'INDEX_SCHEMA')
    desc = [x for x in idx['manifests'] if x.get('platform', {}).get('os') == 'linux' and x.get('platform', {}).get('architecture') == 'amd64']
    require(len(desc) == 1 and desc[0]['digest'] == image['manifest'], 'AMD64_MANIFEST_MISMATCH')
    report['index'] = 'PASS_BYTES'
    manifest = json_blob(root, image['manifest'], desc[0]['size'])
    require(manifest['schemaVersion'] == 2, 'MANIFEST_SCHEMA')
    require(manifest['config']['digest'] == image['config'], 'CONFIG_DESCRIPTOR_MISMATCH')
    expected = [('sha256:' + x, n) for x, n in image['layers']]
    require([(x['digest'], x['size']) for x in manifest['layers']] == expected, 'LAYER_DESCRIPTOR_MISMATCH')
    report['manifest'] = 'PASS_BYTES_AND_ORDERED_DESCRIPTORS'
    config = json_blob(root, image['config'], manifest['config']['size'])
    require(config['os'] == 'linux' and config['architecture'] == 'amd64', 'CONFIG_PLATFORM_MISMATCH')
    require('PG_VERSION=' + image['package'] in config['config']['Env'], 'CONFIG_PG_VERSION_MISMATCH')
    diffs = config['rootfs']['diff_ids']
    require(config['rootfs']['type'] == 'layers' and len(diffs) == len(expected), 'CONFIG_DIFF_IDS_MISMATCH')
    report['config'] = 'PASS_BYTES_AND_METADATA'
    for (digest, size), diff, layer in zip(expected, diffs, manifest['layers']):
        h = hex_digest(digest)
        p = check_file(root, h, h, size)
        require(layer['mediaType'] in ('application/vnd.oci.image.layer.v1.tar+gzip', 'application/vnd.docker.image.rootfs.diff.tar.gzip'), 'UNEXPECTED_LAYER_MEDIA_TYPE')
        with gzip.open(p, 'rb') as f:
            require(sha_stream(f) == hex_digest(diff), 'UNCOMPRESSED_DIFF_ID_MISMATCH: ' + h)
        report['layers_verified'] += 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock', type=Path, required=True)
    p.add_argument('--lock-sha256', required=True)
    p.add_argument('--oci-blobs', type=Path, required=True, help='directory of original registry blobs named by bare sha256; not docker-save tar')
    p.add_argument('--wheel-dir', type=Path, required=True)
    args = p.parse_args()
    report = {'status': 'HOLD', 'index': 'NOT_RUN', 'manifest': 'NOT_RUN', 'config': 'NOT_RUN', 'layers_verified': 0, 'wheels_verified': 0, 'libpq': 'NOT_RUN', 'security_license_approval': 'HOLD', 'actual_pg': '0/13 NOT_RUN', 'install': False, 'db_create': False, 'execute_pg_tests': False}
    try:
        require(args.lock.is_file() and not args.lock.is_symlink(), 'LOCK_MISSING_OR_LINK')
        with args.lock.open('rb') as f:
            require(sha_stream(f) == args.lock_sha256, 'LOCK_HASH_MISMATCH')
        lock = json.loads(args.lock.read_bytes())
        require(lock['schema'] == 'AIOS.CL06.review-candidate.v1' and lock['status'] == 'HOLD_NOT_APPROVED' and all(v is False for v in lock['operations'].values()), 'NOT_A_REVIEW_LOCK')
        require(len(lock['image']['layers']) == 13 and len(lock['client']['wheels']) == 2, 'PIN_COUNTS')
        # Independent checks: a missing image must not stop existing wheel hash collection.
        errors = []
        try:
            verify_image(args.oci_blobs.resolve(), lock['image'], report)
        except (OSError, ValueError, KeyError, TypeError, EOFError, AttributeError) as exc:
            errors.append('IMAGE: ' + str(exc))
        for w in lock['client']['wheels']:
            try:
                check_file(args.wheel_dir.resolve(), w['file'], w['sha256'], w['bytes'])
                report['wheels_verified'] += 1
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append('WHEEL: ' + str(exc))
        report['errors'] = errors
        if not errors:
            report['status'] = 'PASS_IMAGE_AND_WHEEL_BYTES_ONLY'
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        report['errors'] = [str(exc)]
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'PASS_IMAGE_AND_WHEEL_BYTES_ONLY' else 1


if __name__ == '__main__':
    sys.exit(main())
