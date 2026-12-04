"""Acquire exact public OCI bytes for CL-06 review; never install or execute them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

LOCK_SHA = 'dcc56caad1724ee1fbe24de68e4b054905300943f0f654bf6f97e1c8c5b47d89'
REG = 'https://registry-1.docker.io/v2/library/postgres/'
AUTH = 'https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/postgres:pull'
ACCEPT = ', '.join(('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json', 'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', value), 'INVALID_DIGEST')
    return value[7:]


class BlobRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        require(req.get_method() == 'GET' and target.scheme == 'https' and target.hostname and not target.username and not target.password and target.port in (None, 443), 'UNSAFE_REDIRECT')
        # Never carry the registry bearer token to a CDN.
        return Request(newurl, method='GET', headers={'Accept-Encoding': 'identity'})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('UNEXPECTED_REDIRECT')


def fetch(url, token=None, manifest=False, blob=False):
    headers = {'Accept-Encoding': 'identity'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if manifest:
        headers['Accept'] = ACCEPT
    return build_opener(BlobRedirect() if blob else NoRedirect()).open(Request(url, headers=headers), timeout=30)


def hash_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def acquire(root, expected, size, limit, opener):
    h = digest(expected)
    target = root / h
    if target.exists() or target.is_symlink():
        require(target.is_file() and target.resolve() == target and (size is None or target.stat().st_size == size) and target.stat().st_size <= limit and hash_file(target) == h, 'EXISTING_FILE_MISMATCH: ' + h)
        return 'REUSED'
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix='.partial-', delete=False) as f:
            tmp = Path(f.name)
            count, sha = 0, hashlib.sha256()
            with opener() as response:
                while chunk := response.read(1024 * 1024):
                    count += len(chunk)
                    require(count <= limit and (size is None or count <= size), 'SIZE_LIMIT: ' + h)
                    sha.update(chunk)
                    f.write(chunk)
            require((size is None or count == size) and sha.hexdigest() == h, 'DOWNLOAD_MISMATCH: ' + h)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, target)  # atomic no-overwrite publication; fail closed if unsupported
        return 'ACQUIRED'
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def run(lockpath, root):
    require(lockpath.is_file() and not lockpath.is_symlink() and hash_file(lockpath) == LOCK_SHA, 'LOCK_HASH_HOLD')
    lock = json.loads(lockpath.read_bytes())
    require(lock['status'] == 'HOLD_NOT_APPROVED' and all(v is False for v in lock['operations'].values()), 'REVIEW_LOCK_REQUIRED')
    image = lock['image']
    require(len(image['layers']) == 13, 'LAYER_COUNT')
    root.mkdir(parents=True, exist_ok=True)
    require(root.is_dir() and not root.is_symlink(), 'OUTPUT_DIR_HOLD')
    root = root.resolve()
    with fetch(AUTH) as response:
        data = json.loads(response.read(128 * 1024))
    token = data.get('token') or data.get('access_token')
    require(isinstance(token, str) and token and len(token) < 65536 and '\r' not in token and '\n' not in token, 'TOKEN_HOLD')
    for key in ('index', 'manifest', 'config'):
        value = image[key]
        kind = 'blobs' if key == 'config' else 'manifests'
        state = acquire(root, value, None, 4 * 1024 * 1024, lambda: fetch(REG + kind + '/' + value, token, manifest=kind == 'manifests', blob=kind == 'blobs'))
        print(key, value, state, flush=True)
    for h, size in image['layers']:
        value = 'sha256:' + h
        state = acquire(root, value, size, size, lambda: fetch(REG + 'blobs/' + value, token, blob=True))
        print('layer', value, state, flush=True)
    print('ACQUIRED_OR_REUSED_16_RAW_BLOBS; VERIFY_WITH_EXISTING_REV71; SECURITY_LICENSE_HOLD; PG_NOT_RUN')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock', type=Path, required=True)
    p.add_argument('--oci-blobs', type=Path, required=True)
    a = p.parse_args()
    try:
        run(a.lock, a.oci_blobs)
    except HTTPError as exc:
        print('HOLD_HTTP', exc.code)  # no URL, token or signed redirect printed
        return 1
    except URLError:
        print('HOLD_NETWORK')
        return 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print('HOLD', type(exc).__name__)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
