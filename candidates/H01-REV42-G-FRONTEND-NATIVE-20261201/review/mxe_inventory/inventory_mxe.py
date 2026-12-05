"""CL05 read-only adapter for the existing CL06 OCI archive reader. No extraction or execution."""
import argparse, hashlib, json, sys, tarfile, shutil
from pathlib import Path
from verify_cl06_artifacts import json_blob, require, hex_digest
from inventory_cl06_image import overlay, packages, STATUS, DOC

MANIFEST='sha256:bbb2b0346962df0c7d258a13c10370e062eb83b5ebe9e657597a2a53a0b73ad1'
CONFIG='sha256:79ce2eaf8e9f8655c7fc97754898c4eec0932ec9572f735a543542e0e2ab5f2e'
REVISION='cfb2c800d051e6821694032e9036b9543dc4a447'

def descriptors(root):
    m=json_blob(root, MANIFEST, 2216)
    require(m['schemaVersion']==2 and m['mediaType']=='application/vnd.docker.distribution.manifest.v2+json','MANIFEST_SCHEMA')
    require(m['config']['digest']==CONFIG and m['config']['size']==4418,'CONFIG_PIN')
    c=json_blob(root, CONFIG, 4418)
    require((c['os'], c['architecture'])==('linux','amd64'),'PLATFORM')
    require(c['config']['Labels']['org.opencontainers.image.revision']==REVISION,'REVISION')
    layers=m['layers']; require(len(layers)==len(c['rootfs']['diff_ids'])==9 and c['rootfs']['type']=='layers','LAYER_COUNT')
    require(all(x['mediaType']=='application/vnd.docker.image.rootfs.diff.tar.gzip' for x in layers),'MEDIA_TYPE')
    result=[(hex_digest(x['digest']),x['size']) for x in layers]
    require(len(set(result))==8,'UNIQUE_LAYER_COUNT')
    return result

def collect(root, layers):
    state,kinds=overlay(root,layers) # compressed hashes and sizes checked by existing reader before scan
    rows=packages(state[STATUS],include_source=True)
    for row in rows:
        name=DOC+'/'+row['package']+'/copyright'; data=state.get(name)
        row['copyright']={'path':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)} if data is not None else {'path':name,'status':'UNRESOLVED_'+kinds.get(name,'missing').upper()}
    return {'status':'PASS_DPKG_INVENTORY_ONLY','manifest':MANIFEST,'config':CONFIG,'package_count':len(rows),'copyright_hash_count':sum('sha256' in x['copyright'] for x in rows),'dpkg_status_sha256':hashlib.sha256(state[STATUS]).hexdigest(),'packages':rows,'layer_descriptors':len(layers),'unique_layers':len(set(layers)),'diff_id_verification':'REUSED_PRIOR_WINDOWS_REPORT_NOT_REPEATED','host_tool_inventory':'HOLD_NOT_DPKG','security_license':'HOLD','build_authorized':False,'free_bytes':shutil.disk_usage(root).free}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--oci-blobs',type=Path,required=True);a=p.parse_args()
    try:
        root=a.oci_blobs.resolve(strict=True);report=collect(root,descriptors(root))
    except (OSError,ValueError,KeyError,TypeError,AttributeError,EOFError,tarfile.TarError) as exc:
        report={'status':'HOLD','reason':str(exc),'build_authorized':False}
    print(json.dumps(report,indent=2));return 0 if report['status']=='PASS_DPKG_INVENTORY_ONLY' else 1

if __name__=='__main__':sys.exit(main())
