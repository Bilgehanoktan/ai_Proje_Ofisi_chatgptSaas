"""Read verified OCI layers; report dpkg packages and copyright-file hashes only.
No extraction, container startup, package install, or security approval.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
from verify_cl06_artifacts import check_file, require, verify_image

STATUS = 'var/lib/dpkg/status'
DOC = 'usr/share/doc'
MAX_METADATA = 16 * 1024 * 1024


def clean(name):
    require(not name.startswith('/') and '\\' not in name and '\0' not in name,
            'UNSAFE_TAR_PATH')
    parts = PurePosixPath(name).parts
    require('..' not in parts, 'UNSAFE_TAR_PATH')
    return '/'.join(parts)


def tracked(p):
    return p == STATUS or p.startswith(DOC + '/') and p.endswith('/copyright')


def ancestor(p, q):
    return p == q or p.startswith(q + '/') or not q


def member_path(member):
    # OCI is a POSIX namespace, never a host filesystem path. A literal
    # backslash in an unrelated regular systemd member is not a separator.
    raw = member.name
    if '\\' not in raw:
        return clean(raw)
    parts = PurePosixPath(raw).parts
    require(not raw.startswith('/') and '\0' not in raw and '..' not in parts,
            'UNSAFE_TAR_PATH')
    name = '/'.join(parts)
    roots = ('etc/systemd/', 'usr/lib/systemd/', 'lib/systemd/')
    require(member.isfile() and name.startswith(roots) and
            not any(p.startswith('.wh.') for p in parts) and
            not (tracked(name) or ancestor(STATUS, name) or
                 ancestor(DOC, name) or name.startswith(DOC + '/')),
            'UNSAFE_TAR_PATH')
    return name


def overlay(root, layers):
    state, kinds = {}, {}
    for digest, size in layers:
        blob = check_file(root, digest, digest, size)
        changes, removals, opaque, seen = {}, [], [], set()
        with tarfile.open(blob, 'r|gz') as tf:
            for member in tf:
                name = member_path(member)
                if not name:
                    continue
                pp = PurePosixPath(name)
                base, parent = pp.name, str(pp.parent)
                parent = '' if parent == '.' else parent
                require(name not in seen, 'DUPLICATE_LAYER_PATH: ' + name)
                seen.add(name)
                if base == '.wh..wh..opq' or base.startswith('.wh.'):
                    require(member.isfile() and member.size == 0, 'INVALID_WHITEOUT')
                    if base == '.wh..wh..opq':
                        opaque.append(parent)
                    else:
                        require(len(base) > 4, 'INVALID_WHITEOUT')
                        removals.append(clean(str(PurePosixPath(parent) / base[4:])))
                    continue
                relevant = tracked(name) or ancestor(STATUS, name) or ancestor(DOC, name) or name.startswith(DOC + '/')
                if not relevant:
                    continue
                kind = 'dir' if member.isdir() else 'file' if member.isfile() else 'link' if member.issym() or member.islnk() else 'other'
                data = None
                if tracked(name) and kind == 'file':
                    require(0 <= member.size <= MAX_METADATA, 'METADATA_SIZE_HOLD')
                    data = tf.extractfile(member).read(MAX_METADATA + 1)
                    require(len(data) == member.size, 'TRUNCATED_METADATA')
                changes[name] = (kind, data)
        # Whiteouts affect lower layers only, irrespective of tar member order.
        for q in removals + opaque:
            for name in list(kinds):
                if ancestor(name, q) and (q in removals or name != q):
                    kinds.pop(name, None); state.pop(name, None)
        for name, (kind, data) in changes.items():
            if kind != 'dir':
                for child in list(kinds):
                    if child != name and ancestor(child, name):
                        kinds.pop(child, None); state.pop(child, None)
            kinds[name] = kind
            state.pop(name, None)
            if data is not None:
                state[name] = data
    # Do not resolve archive links or trust files hidden beneath them.
    for p in list(state):
        parents = PurePosixPath(p).parents
        require(all(kinds.get(str(a), 'dir') == 'dir' for a in parents), 'METADATA_ANCESTOR_NOT_DIRECTORY: ' + p)
    require(STATUS in state and kinds.get(STATUS) == 'file', 'DPKG_STATUS_MISSING_OR_LINK')
    return state, kinds


def packages(raw, *, include_source=False):
    result, seen = [], set()
    for para in re.split(r'\n\s*\n', raw.decode('utf-8', 'strict').strip()):
        fields = {}
        for line in para.splitlines():
            if line.startswith((' ', '\t')):
                continue
            k, sep, v = line.partition(':')
            require(sep and k not in fields, 'INVALID_DPKG_STATUS_FIELD')
            fields[k] = v.strip()
        if fields.get('Status') != 'install ok installed':
            continue
        name, arch, ver = (fields.get(k, '') for k in ('Package', 'Architecture', 'Version'))
        require(re.fullmatch(r'[a-z0-9][a-z0-9+.-]*', name) and re.fullmatch(r'[a-z0-9-]+', arch) and ver and not any(c.isspace() for c in ver), 'INVALID_PACKAGE_ID')
        key = (name, arch)
        require(key not in seen, 'DUPLICATE_PACKAGE_ID')
        seen.add(key)
        row = {'package': name, 'architecture': arch, 'version': ver}
        if include_source:
            source = fields.get('Source', name)
            match = re.fullmatch(r'([a-z0-9][a-z0-9+.-]*)(?: \(([^\s()]+)\))?', source)
            require(match is not None, 'INVALID_SOURCE_FIELD')
            row.update(source_package=match[1], source_version=match[2] or ver)
        result.append(row)
    require(result, 'EMPTY_DPKG_INVENTORY')
    return sorted(result, key=lambda x: (x['package'], x['architecture']))


def inventory(root, image):
    verification = {'layers_verified': 0}
    verify_image(root, image, verification)
    state, kinds = overlay(root, image['layers'])
    rows = packages(state[STATUS])
    pg = [p for p in rows if p['package'] == 'postgresql-16' and p['architecture'] == 'amd64']
    require(len(pg) == 1 and pg[0]['version'] == image['package'], 'INSTALLED_PG_PACKAGE_MISMATCH')
    for p in rows:
        path = DOC + '/' + p['package'] + '/copyright'
        data = state.get(path)
        p['copyright'] = {'path': path, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)} if data is not None else {'path': path, 'status': 'UNRESOLVED_' + kinds.get(path, 'missing').upper()}
    return {'status': 'PASS_DPKG_INVENTORY_ONLY', 'image_manifest': image['manifest'], 'layers_verified': verification['layers_verified'], 'dpkg_status_sha256': hashlib.sha256(state[STATUS]).hexdigest(), 'package_count': len(rows), 'copyright_hash_count': sum('sha256' in p['copyright'] for p in rows), 'packages': rows, 'security_license_approval': 'HOLD', 'actual_pg': '0/13 NOT_RUN'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock', type=Path, required=True)
    p.add_argument('--lock-sha256', required=True)
    p.add_argument('--oci-blobs', type=Path, required=True)
    a = p.parse_args()
    try:
        lockfile = check_file(a.lock.parent.resolve(), a.lock.name, a.lock_sha256)
        lock = json.loads(lockfile.read_bytes())
        require(lock['schema'] == 'AIOS.CL06.review-candidate.v1' and lock['status'] == 'HOLD_NOT_APPROVED' and all(x is False for x in lock['operations'].values()), 'NOT_REVIEW_LOCK')
        require(len(lock['image']['layers']) == 13, 'PIN_COUNTS')
        report = inventory(a.oci_blobs.resolve(), lock['image'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, tarfile.TarError) as exc:
        report = {'status': 'HOLD', 'reason': str(exc), 'security_license_approval': 'HOLD', 'actual_pg': '0/13 NOT_RUN'}
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'PASS_DPKG_INVENTORY_ONLY' else 1


if __name__ == '__main__':
    sys.exit(main())
