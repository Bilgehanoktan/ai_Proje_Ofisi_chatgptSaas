"""Synthetic isolated-container checks; never install packages or run actual APT."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

SCRIPT = Path(__file__).with_name('apply_cl06_overlay.sh').resolve()
PINS = [line.split() for line in SCRIPT.read_text().split("<<'PINS'\n",1)[1].split('\nPINS',1)[0].splitlines()]
MOUNT = Path('/overlay')
assert os.environ.get('CL06_SYNTHETIC_TEST') == '1', 'explicit isolated fixture invocation required'
assert not MOUNT.exists() and not MOUNT.is_symlink(), 'refuse to touch existing /overlay'

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

with tempfile.TemporaryDirectory(prefix='cl06-fixture-') as tmp:
    root = Path(tmp)
    overlay = root/'overlay'; overlay.mkdir()
    binpath = root/'bin'; binpath.mkdir()
    for name, arch, old, new in PINS:
        pkg = root/'pkg'; ctrl = pkg/'DEBIAN'; ctrl.mkdir(parents=True, exist_ok=True)
        (ctrl/'control').write_text(f'Package: {name}\nVersion: {new}\nArchitecture: {arch}\nMaintainer: Test <test@example.invalid>\nDescription: synthetic fixture only\n')
        subprocess.run(['/usr/bin/dpkg-deb','--build',str(pkg),str(overlay/f'{name}.deb')],check=True,stdout=subprocess.DEVNULL)
    sums = overlay/'SHA256SUMS'
    sums.write_text(''.join(f'{sha(p)}  {p.name}\n' for p in sorted(overlay.glob('*.deb'))))
    base = Path(__file__).with_name('base-inventory.txt')
    assert sha(base) == 'd1a7ac6bb4df8d6131c936381bd1a0512fa5c5a7c6baabe994a1c2f2a2d69088'
    inventory = root/'inventory'
    original_inventory = ''.join('\t'.join(line.split())+'\tii \n' for line in base.read_text().splitlines())
    inventory.write_text(original_inventory)
    solver = root/'solver'
    baseline = ''.join(f'Inst {name} [{old}] ({new} local-deb [{arch}])\n' for name,arch,old,new in PINS)
    marker = root/'unexpected-install'
    mocks = {
       'dpkg': '#!/bin/sh\ncase "$1" in --print-architecture) echo amd64;; --audit) :;; *) exit 99;; esac\n',
       'dpkg-query': '#!/bin/sh\ncase "$*" in *postgresql-16*) printf "%s" "${FIXTURE_PG:-16.16-1.pgdg12+1}";; *) cat "$FIXTURE_INVENTORY"; [ "${FIXTURE_QUERY_FAIL:-0}" = 0 ];; esac\n',
       'apt-get': '#!/bin/sh\nif [ "$1" != -s ]; then touch "$FIXTURE_MARKER"; exit 99; fi\ncat "$FIXTURE_SOLVER"\n[ "${FIXTURE_APT_FAIL:-0}" = 0 ]\n',
    }
    for name, body in mocks.items():
        f=binpath/name; f.write_text(body); f.chmod(0o700)
    env = os.environ.copy(); env.update(PATH=f'{binpath}:/usr/bin:/bin',FIXTURE_INVENTORY=str(inventory),FIXTURE_SOLVER=str(solver),FIXTURE_MARKER=str(marker))
    def run(name, plan=baseline, expected=False, extra=None, args=None):
        solver.write_text(plan)
        e=env| (extra or {})
        result=subprocess.run(['/bin/sh',str(SCRIPT),*(args or [sha(sums),'--preflight-only'])],env=e,text=True,capture_output=True)
        assert (result.returncode==0)==expected,(name,result.returncode,result.stderr,result.stdout[-1000:])
        assert not marker.exists(),f'{name}: install attempted'
        assert ('CL06_PREFLIGHT_ONLY:' in result.stdout)==expected,(name,result.stdout[-1000:])
        if expected:
            assert 'BEFORE_INVENTORY_BEGIN' in result.stdout and 'EXPECTED_INVENTORY_END' in result.stdout
        print(f'PASS {name} (exit={result.returncode}; no install)')
    MOUNT.symlink_to(overlay, target_is_directory=True)
    try:
        run('exact seven upgrade plan',expected=True)
        run('wrong target version',baseline.replace(PINS[0][3]+' local-deb','0 local-deb',1))
        run('wrong old version',baseline.replace('['+PINS[0][2]+']','[0]',1))
        run('extra installation',baseline+'Inst fixture [1] (2 local-deb [amd64])\n')
        run('missing upgrade','\n'.join(baseline.splitlines()[1:])+'\n')
        run('package removal',baseline+'Remv fixture [1]\n')
        run('apt failure',extra={'FIXTURE_APT_FAIL':'1'})
        run('inventory command failure',extra={'FIXTURE_QUERY_FAIL':'1'})
        run('wrong PostgreSQL base',extra={'FIXTURE_PG':'16.15-1'})
        run('unknown mode',args=[sha(sums),'--unknown'])
        run('wrong overlay hash',args=['0'*64,'--preflight-only'])
        inventory.write_text(original_inventory.replace('apt\tamd64\t2.6.2\t', 'apt\tamd64\t2.6.3\t', 1))
        run('unrelated installed version drift')
        inventory.write_text(original_inventory.replace('apt\tamd64\t2.6.2\t', 'apt\tarm64\t2.6.2\t', 1))
        run('unrelated installed architecture drift')
        inventory.write_text(original_inventory.replace('apt\tamd64\t2.6.2\t', 'other-apt\tamd64\t2.6.2\t', 1))
        run('same-count package substitution')
        inventory.write_text(original_inventory)

    finally:
        assert MOUNT.is_symlink() and MOUNT.resolve()==overlay.resolve()
        MOUNT.unlink()
print('14/14 synthetic checks PASS; real package manager/physical PG/native build NOT_RUN')
