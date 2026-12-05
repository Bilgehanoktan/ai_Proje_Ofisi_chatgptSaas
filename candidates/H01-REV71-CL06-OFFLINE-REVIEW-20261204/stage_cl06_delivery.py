"""Prepare exact CL-06 offline overlay inputs; never install or approve execution."""
import hashlib
import io
import json
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import verify_cl06_overlay as verifier

ZIP_SHA256 = '18e5759fc812a5064b7e0368cd9acc5494dbc9d8d25256b5855d9639ea02c6fd'
KEYRINGS = {
    'debian-archive-bookworm-security-automatic.gpg': '8bdddebd345030721f22d0f6a7291a4791a2183621bd444cc6a683d7ade73a6e',
    'debian-archive-bullseye-security-automatic.gpg': 'e551f90fa954a65b3b6c54160f9d8485bee806318afe7a6998c4d9bece8e0df3',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stage(archive, keyring_dir, destination):
    archive = archive.read_bytes()
    require(sha(archive) == ZIP_SHA256, 'delivery SHA256 mismatch')
    require(not destination.exists() and not destination.is_symlink(), 'destination already exists')
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp)
        ring = root / 'trusted.gpg'
        keys = []
        for name, expected in KEYRINGS.items():
            data = (keyring_dir / name).read_bytes()
            require(sha(data) == expected, 'trusted keyring mismatch: ' + name)
            keys.append(data)
        ring.write_bytes(b''.join(keys))
        debs = root / 'debs'
        debs.mkdir()
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            require(len(names) == len(set(names)), 'duplicate archive member')
            require(z.testzip() is None, 'archive CRC mismatch')
            selected = [n for n in names if n.startswith('debs/') and n.endswith('.deb')]
            require(len(selected) == 7, 'expected seven package members')
            for name in ['InRelease', 'Packages.xz'] + selected:
                info = z.getinfo(name)
                mode = stat.S_IFMT(info.external_attr >> 16)
                require(mode in (0, stat.S_IFREG), 'nonregular archive member')
                target = root / name
                require(target.parent in (root, debs) and target.name not in ('', '.', '..')
                        and '\\' not in name and ':' not in name, 'unsafe archive member')
                target.write_bytes(z.read(info))
        # Existing verifier keeps strict gpgv exit status, Bookworm primary and expiry.
        result = verifier.main(root, ring)
        packages = result['packages']
        require(len(packages) == 7 and {p['package'] for p in packages} == set(verifier.PINS), 'unexpected verified identities')
        ready = root / 'overlay'
        ready.mkdir()
        sums = []
        controls = {}
        for p in sorted(packages, key=lambda x: x['filename']):
            name = p['filename']
            require(Path(name).name == name and '\\' not in name and ':' not in name and name.endswith('.deb'), 'unsafe verified filename')
            data = (debs / name).read_bytes()
            require(sha(data) == p['sha256'] and len(data) == p['bytes'], 'verified package changed')
            (ready / name).write_bytes(data)
            sums.append(f"{p['sha256']}  {name}\n")
            controls[p['package']] = subprocess.check_output(['dpkg-deb', '-f', str(ready / name)], text=True)
        require(len({p['filename'] for p in packages}) == 7, 'duplicate verified filenames')
        sums_data = ''.join(sums).encode('ascii')
        (ready / 'SHA256SUMS').write_bytes(sums_data)
        # Exclusive destination; no replacement of prior evidence or staging.
        destination.mkdir()
        try:
            for file in ready.iterdir():
                with (destination / file.name).open('xb') as out:
                    out.write(file.read_bytes())
        except Exception:
            # A partial destination is not an authorized overlay; retain for inspection.
            raise
        return {'classification': 'VERIFIED_STAGING_ONLY_NOT_BUILD_APPROVAL',
                'archive_sha256': ZIP_SHA256, 'keyrings': KEYRINGS,
                'verification': result, 'package_controls': controls,
                'overlay_sums_sha256': sha(sums_data), 'status': 'HOLD_PENDING_SECURITY_LICENSE_AND_BUILD_REVIEW'}


if __name__ == '__main__':
    try:
        if len(sys.argv) != 4:
            raise ValueError('usage: stage_cl06_delivery.py ZIP KEYRING_DIR NEW_OVERLAY_DIR')
        print(json.dumps(stage(*(Path(a) for a in sys.argv[1:])), indent=2))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print('HOLD: ' + str(exc), file=sys.stderr)
        sys.exit(2)
