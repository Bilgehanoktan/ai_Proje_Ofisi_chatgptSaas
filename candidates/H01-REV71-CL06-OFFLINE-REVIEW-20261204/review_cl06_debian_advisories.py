"""Offline CL-06 Debian bookworm triage. Never grants clearance or executes packages."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

DPKG = '/usr/bin/dpkg'
URL = 'https://security-tracker.debian.org/tracker/data/json'
NAME = r'[a-z0-9][a-z0-9+.-]*'


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('DUPLICATE_JSON_KEY: ' + key)
        result[key] = value
    return result


def checked(path, pin, limit):
    if not re.fullmatch(r'[0-9a-f]{64}', pin):
        raise ValueError('INVALID_SHA256_PIN')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or hashlib.sha256(data).hexdigest() != pin:
        raise ValueError('INPUT_SIZE_OR_HASH_MISMATCH: ' + str(path))
    return data


def valid_version(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9][A-Za-z0-9.+:~\-]*', version):
        return False
    return subprocess.run([DPKG, '--validate-version', version], capture_output=True, timeout=5).returncode == 0


def installed(raw, count):
    rows = []
    seen = set()
    for para in re.split(r'\n[ \t]*\n', raw.decode('utf-8', 'strict').strip()):
        fields = {}
        for line in para.splitlines():
            if line.startswith((' ', '\t')):
                continue
            key, sep, value = line.partition(':')
            if not sep or key in fields:
                raise ValueError('INVALID_DPKG_STATUS_FIELD')
            fields[key] = value.strip()
        if fields.get('Status') != 'install ok installed':
            continue
        name, arch, version = (fields[k] for k in ('Package', 'Architecture', 'Version'))
        if not re.fullmatch(NAME, name) or not re.fullmatch(r'[a-z0-9-]+', arch) or not valid_version(version):
            raise ValueError('INVALID_PACKAGE_ID')
        if (name, arch) in seen:
            raise ValueError('DUPLICATE_PACKAGE_ID')
        seen.add((name, arch))
        src = fields.get('Source', name)
        m = re.fullmatch(r'(' + NAME + r')(?: \(([^()]+)\))?', src)
        if not m:
            raise ValueError('INVALID_SOURCE_FIELD')
        source, explicit = m.groups()
        source_version = explicit or version
        if not valid_version(source_version):
            raise ValueError('INVALID_SOURCE_VERSION')
        # Do not guess a source version from a binary-only rebuild suffix.
        ambiguous = explicit is None and bool(re.search(r'\+b[0-9]+$', version))
        rows.append(dict(package=name, architecture=arch, version=version, source=source,
                         source_version=None if ambiguous else source_version,
                         source_field=fields.get('Source'),
                         vendor_review='pgdg' in (version + source_version).lower()))
    if len(rows) != count:
        raise ValueError('PACKAGE_COUNT_MISMATCH: ' + str(len(rows)))
    return sorted(rows, key=lambda row: (row['package'], row['architecture']))


def issue_state(version, release):
    if not isinstance(release, dict):
        return 'HOLD_RELEASE_MISSING'
    status, fixed = release.get('status'), release.get('fixed_version')
    if status == 'open':
        return 'HOLD_TRACKER_OPEN'
    if status != 'resolved':
        return 'HOLD_TRACKER_UNKNOWN'
    if fixed == '0':
        return 'TRACKER_NOT_AFFECTED'
    if not valid_version(fixed):
        return 'HOLD_FIXED_VERSION_UNKNOWN'
    result = subprocess.run([DPKG, '--compare-versions', version, 'ge', fixed],
                            capture_output=True, timeout=5).returncode
    if result not in (0, 1):
        raise ValueError('DPKG_COMPARE_FAILED')
    return 'TRACKER_FIXED_AT_PIN' if result == 0 else 'HOLD_INSTALLED_BELOW_FIX'


def review(rows, tracker):
    if not isinstance(tracker, dict) or not tracker:
        raise ValueError('INVALID_TRACKER_ROOT')
    for row in rows:
        if row['vendor_review']:
            row['status'] = 'HOLD_PGDG_VENDOR_REVIEW'
        elif row['source_version'] is None:
            row['status'] = 'HOLD_SOURCE_VERSION_AMBIGUOUS'
        elif not isinstance(tracker.get(row['source']), dict) or not tracker[row['source']]:
            row['status'] = 'HOLD_NO_SOURCE_RECORD'
        else:
            findings = []
            for issue, data in sorted(tracker[row['source']].items()):
                releases = data.get('releases') if isinstance(data, dict) else None
                release = releases.get('bookworm') if isinstance(releases, dict) else None
                state = issue_state(row['source_version'], release)
                findings.append(dict(issue=issue, state=state, release=release))
            row['findings'] = findings
            row['status'] = ('HOLD_ADVISORY_REVIEW' if any(x['state'].startswith('HOLD') for x in findings)
                             else 'TRACKER_ROWS_REVIEWED_ONLY')
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('status', 'tracker'):
        parser.add_argument('--' + name, type=Path, required=True)
        parser.add_argument('--' + name + '-sha256', required=True)
    args = parser.parse_args()
    try:
        raw = checked(args.status, args.status_sha256, 16 * 1024 * 1024)
        data = checked(args.tracker, args.tracker_sha256, 256 * 1024 * 1024)
        tracker = json.loads(data, object_pairs_hook=unique)
        rows = review(installed(raw, 155), tracker)
        report = dict(classification='OFFLINE_TRACKER_TRIAGE_ONLY', source_url=URL,
                      status_sha256=args.status_sha256, tracker_sha256=args.tracker_sha256,
                      package_count=len(rows), rows=rows, security_approval='HOLD',
                      lock='HOLD_NOT_APPROVED')
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status='HOLD', reason=str(exc), security_approval='HOLD')))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
