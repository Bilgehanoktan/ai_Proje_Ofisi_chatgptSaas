"""CL06 review-only: resolve doc symlinks in verified OCI namespace, never host paths."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tarfile
from inventory_cl06_image import DOC, STATUS, overlay, packages
from verify_cl06_artifacts import check_file, require, verify_image

TARGETS = ('libgcc-s1', 'libstdc++6', 'libncursesw6')
PREFIX = tuple(DOC.split('/'))


def normalize_target(path, target):
    require(target and '\\' not in target and '\0' not in target, 'UNSAFE_DOC_TARGET')
    if target.startswith('/'):
        require(target.startswith('/' + DOC + '/'), 'DOC_TARGET_OUTSIDE_ROOT')
        parts = list(PREFIX)
        rest = target[len(DOC)+2:].split('/')
    else:
        parts = path.split('/')[:-1]
        rest = target.split('/')
    # Reject internal parent traversals: lexical normalization across an
    # intermediate symlink could otherwise misrepresent POSIX resolution.
    descended = False
    for part in rest:
        if part in ('', '.'):
            continue
        if part == '..':
            require(not descended, 'INTERNAL_PARENT_TRAVERSAL_HOLD')
            require(len(parts) > len(PREFIX), 'DOC_TARGET_OUTSIDE_ROOT')
            parts.pop()
        else:
            descended = True
            parts.append(part)
    require(tuple(parts[:len(PREFIX)]) == PREFIX, 'DOC_TARGET_OUTSIDE_ROOT')
    return '/'.join(parts)


def resolve(path, state, kinds, observed):
    chain, seen = [], set()
    for _ in range(32):
        require(path not in seen, 'DOC_LINK_CYCLE')
        seen.add(path)
        parts = path.split('/')
        require(tuple(parts[:len(PREFIX)]) == PREFIX, 'DOC_TARGET_OUTSIDE_ROOT')
        for i in range(1, len(parts)+1):
            node = '/'.join(parts[:i])
            kind = kinds.get(node, 'dir' if i < len(parts) else 'missing')
            if kind == 'link':
                require(node in observed['links'], 'HARDLINK_OR_UNKNOWN_HOLD')
                raw = observed['links'][node]
                new = normalize_target(node, raw)
                suffix = '/'.join(parts[i:])
                chain.append({'path': node, 'target': raw, 'layer': observed['origins'][node]})
                path = new + ('/' + suffix if suffix else '')
                break
            if i < len(parts):
                require(kind == 'dir', 'DOC_NON_DIRECTORY_ANCESTOR')
        else:
            require(len(parts) == len(PREFIX)+2 and parts[-1] == 'copyright', 'NOT_PACKAGE_COPYRIGHT')
            require(kinds.get(path) == 'file' and path in state, 'COPYRIGHT_NOT_REGULAR_OR_MISSING')
            data = state[path]
            return {'resolved_path': path, 'target_package': parts[-2], 'links': chain,
                    'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data),
                    'layer': observed['origins'][path]}
    raise ValueError('DOC_LINK_DEPTH_HOLD')


def review(root, image):
    v = {'layers_verified': 0}
    verify_image(root, image, v)
    observed = {}
    state, kinds = overlay(root, image['layers'], observed=observed)
    rows = packages(state[STATUS], include_source=True)
    pg = [p for p in rows if p['package'] == 'postgresql-16' and p['architecture'] == 'amd64']
    require(len(pg) == 1 and pg[0]['version'] == image['package'], 'INSTALLED_PG_PACKAGE_MISMATCH')
    result = []
    for name in TARGETS:
        matches = [p for p in rows if p['package'] == name and p['architecture'] in ('amd64', 'all')]
        item = {'package': name, 'status': 'HOLD', 'installed': matches}
        try:
            require(len(matches) == 1, 'AMBIGUOUS_OR_MISSING_PACKAGE')
            proof = resolve(DOC+'/'+name+'/copyright', state, kinds, observed)
            targets = [p for p in rows if p['package'] == proof['target_package'] and p['architecture'] in ('amd64', 'all')]
            require(len(targets) == 1, 'AMBIGUOUS_OR_MISSING_TARGET_PACKAGE')
            item.update(proof=proof, target_installed=targets[0], status='PASS_DOC_BYTES_ONLY')
        except (ValueError, KeyError) as exc:
            item['reason'] = str(exc)
        result.append(item)
    return {'status': 'PASS_ALIAS_BYTES_ONLY' if all(x['status']=='PASS_DOC_BYTES_ONLY' for x in result) else 'HOLD',
            'image_manifest': image['manifest'], 'layers_verified': v['layers_verified'],
            'layer_member_counts': observed['layers'], 'dpkg_status_sha256': hashlib.sha256(state[STATUS]).hexdigest(),
            'package_count': len(rows), 'aliases': result, 'security_license_approval': 'HOLD', 'actual_pg': '0/13 NOT_RUN'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock', type=Path, required=True)
    p.add_argument('--lock-sha256', required=True)
    p.add_argument('--oci-blobs', type=Path, required=True)
    a = p.parse_args()
    try:
        lock = json.loads(check_file(a.lock.parent.resolve(), a.lock.name, a.lock_sha256).read_bytes())
        require(lock['schema']=='AIOS.CL06.review-candidate.v1' and lock['status']=='HOLD_NOT_APPROVED' and all(x is False for x in lock['operations'].values()), 'NOT_REVIEW_LOCK')
        require(len(lock['image']['layers'])==13, 'PIN_COUNTS')
        result = review(a.oci_blobs.resolve(), lock['image'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, tarfile.TarError) as exc:
        result = {'status':'HOLD','reason':str(exc),'security_license_approval':'HOLD','actual_pg':'0/13 NOT_RUN'}
    print(json.dumps(result, indent=2))
    return 0 if result['status']=='PASS_ALIAS_BYTES_ONLY' else 1


if __name__ == '__main__':
    sys.exit(main())
