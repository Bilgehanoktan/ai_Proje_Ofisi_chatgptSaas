#!/usr/bin/env python3
"""CL05: read-only verification of the exact MXE overlay on the real base.
Never installs packages or launches containers. Run in an egress-denied disposable base.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

BASE_STATUS = '7819b686d90542c628d5b7f5bc433982efe66a720c3b1399a1235cf4e7daf84a'
SUMS_HASH = 'a3f5bc8df0adf359eb471e49e3624a3133d71ff93fc115d6601383cb7bb0c06a'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def regular(path):
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)),
            f'unsafe file: {path}')
    return path.read_bytes()


def parse_sums(raw):
    rows = {}
    for line in raw.decode('ascii').splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.+~:-]+\.deb)', line)
        require(match is not None, 'invalid manifest row')
        digest, name = match.groups()
        require(name not in rows, 'duplicate manifest entry')
        rows[name] = digest
    return rows


def inventory(text):
    rows = {}
    for line in text.splitlines():
        name, arch, version, status = line.split('\t')
        if status != 'ii ':
            continue
        key = (name, arch)
        require(key not in rows, 'duplicate installed package')
        rows[key] = version
    return rows


def plan_map(plan):
    out = {}
    for row in plan:
        key = (row['package'], row['architecture'])
        require(key not in out, 'duplicate plan package')
        out[key] = (row['before'], row['after'])
    return out


def solver_changes(log, expected):
    actual = {}
    for line in log.splitlines():
        require(not re.match(r'^(Remv|Purg) ', line), 'unexpected removal')
        if not line.startswith('Inst '):
            continue
        match = re.fullmatch(r'Inst (\S+)(?: \[([^\]]+)\])? \((\S+) .*\[([^\]]+)\]\)(?: .*)?', line)
        require(match is not None, 'unrecognized solver install row')
        name, old, new, arch = match.groups()
        if ':' in name:
            name, suffix = name.rsplit(':', 1)
            require(suffix == arch, 'solver architecture mismatch')
        key = (name, arch)
        require(key not in actual, 'duplicate solver install row')
        actual[key] = (old, new)
    require(actual == expected, 'solver plan mismatch')
    return actual


def project(base, plan):
    after = dict(base)
    for key, (old, new) in plan.items():
        require((key in base) == (old is not None) and base.get(key) == old,
                'unexpected initial version: ' + str(key))
        after[key] = new
    return after


def run(argv):
    return subprocess.check_output(argv, text=True, env={**os.environ, 'LC_ALL': 'C'})


def verify(directory, lock):
    require(lock['status'] == 'HOLD_NOT_APPROVED' and lock['operations']['install'] is False,
            'not the reviewed preflight lock')
    require(lock['base_status_sha256'] == BASE_STATUS and lock['overlay_manifest_sha256'] == SUMS_HASH,
            'review lock identity mismatch')
    require(sha(regular(Path('/var/lib/dpkg/status'))) == BASE_STATUS, 'base status mismatch')
    require(run(['dpkg', '--print-architecture']).strip() == 'amd64', 'wrong architecture')
    require(not run(['dpkg', '--audit']).strip(), 'dpkg audit failed')
    raw = regular(directory / 'apt-overlay.sha256')
    require(sha(raw) == SUMS_HASH, 'manifest hash mismatch')
    sums = parse_sums(raw)
    require(len(sums) == 39 and set(sums) == {p.name for p in directory.glob('*.deb')},
            'wrong overlay files')
    expected = plan_map(lock['plan'])
    require(len(expected) == 39 and sum(old is None for old, _ in expected.values()) == 3,
            'wrong plan size')
    controls = {}
    paths = []
    for filename, digest in sorted(sums.items()):
        path = directory / filename
        require(sha(regular(path)) == digest, 'deb hash mismatch: ' + filename)
        fields = [run(['dpkg-deb', '-f', str(path), field]).strip()
                  for field in ('Package', 'Architecture', 'Version')]
        key = tuple(fields[:2])
        require(key not in controls, 'duplicate control identity')
        controls[key] = fields[2]
        paths.append(str(path))
    require(controls == {k: v[1] for k, v in expected.items()}, 'native control mismatch')
    fmt = '${Package}\t${Architecture}\t${Version}\t${db:Status-Abbrev}\n'
    before = inventory(run(['dpkg-query', '-W', '-f=' + fmt]))
    require(len(before) == 512, 'base inventory count mismatch')
    after = project(before, expected)
    require(len(after) == 515, 'projected inventory count mismatch')
    log = run(['apt-get', '-s', '--no-download', '--no-remove', '--no-install-recommends',
               'install', *paths])
    solver_changes(log, expected)
    require(sha(regular(Path('/var/lib/dpkg/status'))) == BASE_STATUS, 'base changed')
    def serial(rows):
        return ''.join(f'{n} {a} {v}\n' for (n, a), v in sorted(rows.items()))
    return {'classification': 'REAL_BASE_OFFLINE_SOLVER_ONLY', 'install': False,
            'before': serial(before), 'projected': serial(after),
            'before_sha256': sha(serial(before).encode()),
            'projected_sha256': sha(serial(after).encode()), 'solver_log': log}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('lock', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.directory.absolute(), json.loads(regular(args.lock.absolute()))), indent=2))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, 'CL05_HOLD: ' + str(exc) + '\n')
