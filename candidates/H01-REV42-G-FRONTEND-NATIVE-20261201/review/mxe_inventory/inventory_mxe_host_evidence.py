"""Targeted read-only MXE evidence: no image extraction, execution or installation."""
import argparse, hashlib, json, pathlib, re, tarfile, posixpath, sys
from collections import defaultdict
M='bbb2b0346962df0c7d258a13c10370e062eb83b5ebe9e657597a2a53a0b73ad1'
C='79ce2eaf8e9f8655c7fc97754898c4eec0932ec9572f735a543542e0e2ab5f2e'
I='3ca378f64ddc4180adc56cb0547b9f010f1571866f944e3d2a4b43814dd06a92'
DOC='usr/share/doc'; MXE='usr/local/mxe'; LIMIT=16*1024*1024

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(f):
    h=hashlib.sha256()
    while b:=f.read(1024*1024):h.update(b)
    return h.hexdigest()

def read_pin(p,h,size=None):
    require(p.is_file() and not p.is_symlink(),'MISSING_OR_LINK '+str(p))
    require(size is None or p.stat().st_size==size,'SIZE '+str(p))
    with p.open('rb') as f:require(digest(f)==h,'HASH '+str(p))
    return p

def path(n):
    q=pathlib.PurePosixPath(n)
    require(not n.startswith('/') and '\0' not in n and '..' not in q.parts,'UNSAFE_PATH '+n)
    return '/'.join(q.parts)

def under(n,p):return n==p or n.startswith(p+'/') or not p

def ancestors(n):return [str(q) for q in pathlib.PurePosixPath(n).parents if str(q)!='.']

def host_path(n):
    if not under(n,MXE):return False
    base=posixpath.basename(n)
    return (n in {MXE+'/.git/HEAD',MXE+'/.git/refs/heads/llvm-mingw-20261105',MXE+'/settings.mk'} or
            ('/bin/' in n and (base in {'cargo','cargo-c','cargo-cbuild','cargo-cinstall','cargo-ctest','rustc','rustdoc','clang','clang++','ld.lld','llvm-ar','meson','ninja','nasm','gcc','g++','cc','autoconf','automake','pkg-config','pe-util'} or base.endswith(('-clang','-clang++','-gcc','-g++','-ar','-ld','-pkg-config')))) or
            (base in {'Cargo.lock','stage0','stage0.json','components','rust-installer-version','manifest-rustc','manifest-cargo','manifest-rust-std-x86_64-unknown-linux-gnu'} and '/.git/' not in n))

def scan(root,layers,rows):
    wanted={DOC+'/'+x['package']+'/copyright' for x in rows if 'sha256' not in x['copyright']}
    # Include only notice candidates from the exact same Debian source-version groups.
    groups={(x['source_package'],x['source_version']) for x in rows if 'sha256' not in x['copyright']}
    known={DOC+'/'+x['package']+'/copyright':x['copyright']['sha256'] for x in rows if 'sha256' in x['copyright'] and (x['source_package'],x['source_version']) in groups}
    doc_targets=wanted|set(known); doc_parents={a for n in doc_targets for a in ancestors(n)}
    state={}; sizes=[]; seen_blobs=set()
    for d in layers:
        h=d['digest'][7:];p=root/h
        if h not in seen_blobs:read_pin(p,h,d['size']);seen_blobs.add(h)
        changes={}; deletes=[]; opaque=[]; regular_bytes=0; members=0
        with tarfile.open(p,'r|gz') as tf:
            for m in tf:
                n=path(m.name); members+=1
                if m.isfile():regular_bytes+=m.size
                if not n:continue
                b=posixpath.basename(n);par=posixpath.dirname(n)
                if b.startswith('.wh.'):
                    require(m.isfile() and m.size==0,'INVALID_WHITEOUT')
                    if b=='.wh..wh..opq':opaque.append(par)
                    else:require(len(b)>4,'INVALID_WHITEOUT');deletes.append(posixpath.join(par,b[4:]))
                    continue
                target=n in doc_targets or n in doc_parents or host_path(n) or n in ancestors(MXE) or (under(n,MXE) and not m.isfile())
                if not target:continue
                require(n not in changes,'DUPLICATE_TRACKED '+n)
                kind='dir' if m.isdir() else 'file' if m.isfile() else 'symlink' if m.issym() else 'hardlink' if m.islnk() else 'other'
                item={'kind':kind,'layer':h,'bytes':m.size}
                if kind in ('symlink','hardlink'):item['link']=m.linkname
                if kind=='file' and (n in doc_targets or host_path(n)):
                    f=tf.extractfile(m); require(f is not None,'NO_FILE '+n)
                    if n in doc_targets:require(m.size<=LIMIT,'NOTICE_TOO_LARGE')
                    item['sha256']=digest(f)
                changes[n]=item
        for q in deletes+opaque:
            for n in list(state):
                if under(n,q) and (q in deletes or n!=q):state.pop(n)
        for n,x in changes.items():
            if x['kind']!='dir':
                for q in list(state):
                    if q!=n and under(q,n):state.pop(q)
            state[n]=x
        sizes.append({'digest':h,'members':members,'regular_file_bytes':regular_bytes})
    results=[]
    for x in rows:
        n=DOC+'/'+x['package']+'/copyright'
        if n not in wanted:continue
        candidates=[DOC+'/'+z['package']+'/copyright' for z in rows if 'sha256' in z['copyright'] and (z['source_package'],z['source_version'])==(x['source_package'],x['source_version'])]
        # Resolve only one observed relative directory symlink within usr/share/doc,
        # with all other ancestors direct directories and a direct regular notice.
        parent=posixpath.dirname(n);link=state.get(parent,{});target=None;status='HOLD_UNRESOLVED'
        if link.get('kind')=='symlink' and not link['link'].startswith('/') and '\\' not in link['link']:
            t=posixpath.normpath(posixpath.join(posixpath.dirname(parent),link['link'],'copyright'))
            if t in candidates and all(state.get(a,{}).get('kind')=='dir' for a in ancestors(t)) and state.get(t,{}).get('kind')=='file' and state[t].get('sha256')==known[t] and all(state.get(a,{}).get('kind')=='dir' for a in ancestors(parent)):
                target=t;status='PASS_OBSERVED_NOTICE_ALIAS'
        results.append({'package':x['package'],'source_package':x['source_package'],'source_version':x['source_version'],'path':n,'directory':link,'notice':state.get(n),'candidate_paths':candidates,'resolved_target':target,'status':status})
    return {'status':'PASS_TARGETED_READ_ONLY_INVENTORY','manifest':M,'inventory_sha256':I,'notice_rows':results,'alias_pass':sum(x['status'].startswith('PASS') for x in results),'host_files':[{**x,'path':n} for n,x in sorted(state.items()) if host_path(n)],'layer_sizes':sizes,'build_authorized':False,'security_license':'HOLD','scope':'Selected host paths and missing notice aliases only; not complete SBOM or runtime proof. Regular byte sum is not peak disk requirement.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--oci-blobs',type=pathlib.Path,required=True);p.add_argument('--inventory',type=pathlib.Path,required=True);a=p.parse_args()
    try:
        root=a.oci_blobs.resolve(strict=True);m=json.loads(read_pin(root/M,M,2216).read_bytes());c=json.loads(read_pin(root/C,C,4418).read_bytes());raw=read_pin(a.inventory,I).read_bytes();j=json.loads(raw.decode('utf-16'));require(j['manifest']=='sha256:'+M and j['config']=='sha256:'+C and len(j['packages'])==512,'INVENTORY_PIN');require(m['config']['digest']=='sha256:'+C and len(m['layers'])==9 and len(c['rootfs']['diff_ids'])==9,'MANIFEST_PIN');r=scan(root,m['layers'],j['packages']);rc=0
    except (OSError,ValueError,KeyError,TypeError,EOFError,tarfile.TarError) as e:r={'status':'HOLD','reason':str(e),'build_authorized':False};rc=1
    print(json.dumps(r,indent=2));return rc
if __name__=='__main__':sys.exit(main())
