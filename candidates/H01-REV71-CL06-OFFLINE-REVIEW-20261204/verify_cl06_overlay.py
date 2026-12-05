"""CL-06 exact seven-package security overlay: offline evidence only, no install."""
import hashlib
import json
import lzma
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath

KEY = '05AB90340C0C5E797F44A8C8254CF3B5AEC0A8F0'
INDEX = 'main/binary-amd64/Packages.xz'
PINS = {
    'libpam-modules': ('amd64', 'pam', '1.5.2-6+deb12u3'),
    'libpam-modules-bin': ('amd64', 'pam', '1.5.2-6+deb12u3'),
    'libpam-runtime': ('all', 'pam', '1.5.2-6+deb12u3'),
    'libpam0g': ('amd64', 'pam', '1.5.2-6+deb12u3'),
    'libzstd1': ('amd64', 'libzstd', '1.5.4+dfsg2-5+deb12u1'),
    'zstd': ('amd64', 'libzstd', '1.5.4+dfsg2-5+deb12u1'),
    'zlib1g': ('amd64', 'zlib', '1:1.2.13.dfsg-1+deb12u1'),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def records(text):
    for block in text.strip().split('\n\n'):
        row = {}
        for line in block.splitlines():
            if line.startswith((' ', '\t')):
                require(bool(row), 'orphan continuation')
                row[last] += '\n' + line.strip()
            else:
                last, sep, value = line.partition(':')
                require(sep and last not in row, 'malformed/duplicate field')
                row[last] = value.strip()
        if row:
            yield row


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_release(release, index, now):
    row, = records(release)
    require(row['Origin'] == 'Debian' and row['Codename'] == 'bookworm-security', 'wrong archive')
    require(parsedate_to_datetime(row['Date']) <= now <= parsedate_to_datetime(row['Valid-Until']), 'stale/future release')
    entries = [line.split() for line in row['SHA256'].splitlines() if line.strip()]
    matches = [x for x in entries if len(x) == 3 and x[2] == INDEX]
    require(matches == [[digest(index), str(len(index)), INDEX]], 'index pin mismatch')


def verify_packages(index, directory):
    rows = list(records(lzma.decompress(index).decode('utf-8')))
    result = []
    for name, (arch, source, version) in PINS.items():
        matches = [r for r in rows if (r.get('Package'), r.get('Architecture'), r.get('Version')) == (name, arch, version)]
        require(len(matches) == 1, 'missing/duplicate exact package: ' + name)
        r = matches[0]
        require(r.get('Source', name) in (source, source + ' (' + version + ')'), 'source mismatch: ' + name)
        path = PurePosixPath(r['Filename'])
        require(not path.is_absolute() and '..' not in path.parts and path.suffix == '.deb', 'unsafe filename')
        file = directory / path.name
        require(file.is_file() and not file.is_symlink(), 'missing/unsafe deb: ' + name)
        data = file.read_bytes()
        require(len(data) == int(r['Size']) and digest(data) == r['SHA256'], 'deb hash/size mismatch: ' + name)
        with tempfile.TemporaryDirectory() as work:
            frozen = Path(work) / 'package.deb'
            frozen.write_bytes(data)
            control = subprocess.check_output(['dpkg-deb', '-f', str(frozen)], text=True)
        c, = records(control)
        require((c['Package'], c['Architecture'], c['Version']) == (name, arch, version), 'deb identity mismatch: ' + name)
        require(c.get('Source', name) in (source, source + ' (' + version + ')'), 'deb source mismatch: ' + name)
        result.append({'package': name, 'architecture': arch, 'source': source, 'version': version, 'filename': path.name, 'repository_path': str(path), 'sha256': digest(data), 'bytes': len(data)})
    require(len({x['filename'] for x in result}) == 7, 'duplicate file')
    require({p.name for p in directory.glob('*.deb')} == {x['filename'] for x in result}, 'unexpected deb')
    return result


def main(root, keyring):
    with tempfile.TemporaryDirectory() as work:
        signed = Path(work) / 'InRelease'
        signed.write_bytes((root / 'InRelease').read_bytes())
        clear = Path(work) / 'Release'
        p = subprocess.run(['gpgv', '--homedir', work, '--keyring', str(keyring.resolve()), '--status-fd', '1', '--output', str(clear), str(signed)], text=True, capture_output=True, check=True)
        signatures = [line.split() for line in p.stdout.splitlines() if line.startswith('[GNUPG:] VALIDSIG ')]
        require(any(s[-1] == KEY for s in signatures), 'wrong signing key')
        index = (root / 'Packages.xz').read_bytes()
        verify_release(clear.read_text(encoding='utf-8'), index, datetime.now(timezone.utc))
        result = verify_packages(index, root / 'debs')
        return {'classification': 'SIGNED_PACKAGE_BYTES_VERIFIED_NOT_BUILD_OR_EXECUTION_APPROVAL', 'base_manifest': 'sha256:d755a91aff87574a57060f86ecc0d55f83ccb51ceec6ec6f904c1210d018d998', 'signing_primary': KEY, 'inrelease_sha256': digest(signed.read_bytes()), 'index_sha256': digest(index), 'packages': result, 'status': 'HOLD_PENDING_DEPENDENCY_LICENSE_RISK_AND_BUILD_REVIEW'}


if __name__ == '__main__':
    try:
        print(json.dumps(main(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, lzma.LZMAError, IndexError) as exc:
        print('HOLD: ' + str(exc), file=sys.stderr)
        sys.exit(2)
