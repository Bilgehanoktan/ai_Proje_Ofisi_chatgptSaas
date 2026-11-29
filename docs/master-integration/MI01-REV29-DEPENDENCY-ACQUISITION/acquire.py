"""AIOS Rev29: isolated source/tarball acquisition only. No installation or execution."""
import argparse, base64, hashlib, json, os, pathlib, re, subprocess, sys, urllib.parse, urllib.request

LOCK_SHA = '036fd649daf67874646018c12de91b6e27bb38acc3a0aef2989f7b67aad06c88'
SOURCES = {
    'openssl': ('https://github.com/openssl/openssl.git', 'a2ae3a4af087d911488f0cca19352cab861f1720', '1438bc023d14b1f4b01756789bfec18de953b3e8'),
    'cryptography': ('https://github.com/pyca/cryptography.git', '4dda5c7fe4ae71b8925f2551910a0ef959df9c7a', '1e7132e1f5ba3d0c7be7989cd15cf10c7d3a157a'),
}

def digest(path, algorithm='sha256'):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, algorithm).digest()

def load_lock(path):
    if digest(path).hex() != LOCK_SHA:
        raise ValueError('LOCK_SHA256_MISMATCH_HOLD')
    packages = json.loads(path.read_bytes())['packages']
    rows = []
    for name, meta in packages.items():
        if not name:
            continue
        url = meta['resolved']; u = urllib.parse.urlsplit(url)
        if u.scheme != 'https' or u.netloc != 'registry.npmjs.org' or u.query or u.fragment or not u.path.endswith('.tgz'):
            raise ValueError(f'UNEXPECTED_REGISTRY_HOLD: {name}')
        sri = meta['integrity']
        if not re.fullmatch(r'sha512-[A-Za-z0-9+/]+={0,2}', sri):
            raise ValueError(f'UNSUPPORTED_INTEGRITY_HOLD: {name}')
        expected = base64.b64decode(sri[7:], validate=True)
        if len(expected) != 64:
            raise ValueError('INVALID_SHA512_HOLD')
        rows.append((name, meta, expected))
    if len(rows) != 61:
        raise ValueError('LOCK_COUNT_MISMATCH_HOLD')
    return rows

class RegistryOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != 'https' or u.netloc != 'registry.npmjs.org':
            raise ValueError('UNEXPECTED_REDIRECT_HOLD')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def acquire_npm(root, rows, report):
    directory = root / 'npm-tarballs'; directory.mkdir()
    opener = urllib.request.build_opener(RegistryOnly())
    report['npm'] = [{'name': name, 'version': meta['version'], 'url': meta['resolved'], 'status': 'NOT_RUN'} for name, meta, _ in rows]
    for index, ((name, meta, expected), row) in enumerate(zip(rows, report['npm']), 1):
        dest = directory / f'{index:03d}-{expected.hex()[:16]}.tgz'
        try:
            h = hashlib.sha512(); size = 0
            with opener.open(meta['resolved'], timeout=45) as response, dest.open('xb') as output:
                if urllib.parse.urlsplit(response.geturl()).netloc != 'registry.npmjs.org':
                    raise ValueError('REGISTRY_MISMATCH_HOLD')
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > 512 * 1024 * 1024:
                        raise ValueError('TARBALL_SIZE_LIMIT_HOLD')
                    h.update(chunk); output.write(chunk)
            if h.digest() != expected:
                raise ValueError('TARBALL_INTEGRITY_MISMATCH_HOLD')
            row.update(status='PASS_BYTES_ONLY', file=str(dest.relative_to(root)), sha512=h.hexdigest(), sha256=digest(dest).hex(), bytes=size)
        except Exception as exc:
            row.update(status='FAIL' if isinstance(exc, ValueError) else 'BLOCKED', reason=str(exc), partial_file=str(dest.relative_to(root)) if dest.exists() else None)
            # Stop on first failure: never treat partial files as usable artifacts.
            print(f"NPM {index}/61 {name}: {row['status']}", flush=True)
            break
        print(f"NPM {index}/61 {name}: {row['status']}", flush=True)

def acquire_sources(root, report):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    # No checkout or execution of third-party code; fetch exact Git objects only.
    for name, (url, commit, tree) in SOURCES.items():
        dst = root / (name + '.git')
        row = {'name': name, 'expected_commit': commit, 'expected_tree': tree, 'status':'NOT_RUN'}
        report['sources'].append(row)
        def git(*args):
            proc = subprocess.run(['git', *args], cwd=root, env=env, text=True, capture_output=True, timeout=240, check=False)
            with (root / f'{name}-git.log').open('a', encoding='utf-8') as log:
                log.write(f'git {list(args)}\nexit={proc.returncode}\n{proc.stdout}\n{proc.stderr}\n')
            if proc.returncode:
                raise RuntimeError(f'GIT_FAILED_{proc.returncode}: {proc.stderr.strip()}')
            return proc.stdout.strip()
        try:
            git('init', '--bare', str(dst))
            git('--git-dir', str(dst), 'fetch', '--no-tags', '--depth=1', url, commit)
            actual = git('--git-dir', str(dst), 'rev-parse', 'FETCH_HEAD')
            actual_tree = git('--git-dir', str(dst), 'rev-parse', 'FETCH_HEAD^{tree}')
            if (actual, actual_tree) != (commit, tree):
                raise ValueError('SOURCE_PIN_MISMATCH_HOLD')
            git('--git-dir', str(dst), 'update-ref', 'refs/heads/pinned-review', commit)
            git('--git-dir', str(dst), 'fsck', '--full', '--no-reflogs')
            row.update(status='PASS_GIT_OBJECTS_ONLY', actual_commit=actual, actual_tree=actual_tree, local_repository=str(dst.relative_to(root)))
        except Exception as exc:
            row.update(status='FAIL' if isinstance(exc, ValueError) else 'BLOCKED', reason=str(exc))
        print(f"SOURCE {name}: {row['status']}", flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=pathlib.Path, help='New output directory; existing directory is refused')
    parser.add_argument('--mode', choices=['check','sources','npm','all'], default='check')
    parser.add_argument('--lock', type=pathlib.Path, default=pathlib.Path(__file__).with_name('package-lock.json'))
    args = parser.parse_args(); rows = load_lock(args.lock)
    print(f'EXACT_LOCK_SHA256=PASS; {len(rows)}/61 SHA512 pins parsed; source pins prepared; no approval')
    if args.mode == 'check':
        return 0
    if args.out is None:
        parser.error('--out is required for acquisition')
    root = args.out.resolve(); root.mkdir(parents=True, exist_ok=False)
    report = {'classification':'ACQUISITION_ONLY_NOT_APPROVED_NOT_INSTALLED', 'lock_sha256':LOCK_SHA, 'sources':[], 'npm':[], 'product_tests':'NOT_RUN', 'acceptance':'HOLD'}
    try:
        if args.mode in ('sources','all'):
            acquire_sources(root,report)
        if args.mode in ('npm','all'):
            acquire_npm(root,rows,report)
    finally:
        (root/'ACQUISITION_REPORT.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    ok_src = args.mode not in ('sources','all') or (len(report['sources'])==2 and all(x['status']=='PASS_GIT_OBJECTS_ONLY' for x in report['sources']))
    ok_npm = args.mode not in ('npm','all') or (len(report['npm'])==61 and all(x['status']=='PASS_BYTES_ONLY' for x in report['npm']))
    print('ACQUISITION_PASS_REVIEW_REQUIRED' if ok_src and ok_npm else 'ACQUISITION_BLOCKED_HOLD')
    return 0 if ok_src and ok_npm else 2

if __name__ == '__main__':
    sys.exit(main())
