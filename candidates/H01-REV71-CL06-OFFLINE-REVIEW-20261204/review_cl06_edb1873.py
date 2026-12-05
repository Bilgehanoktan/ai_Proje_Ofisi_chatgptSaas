"""CL06 -3 static archive evidence only; no extraction, DLL loading or approval."""
import argparse
import hashlib
import json
import stat
import struct
import sys
import zipfile
from pathlib import Path

ARCHIVE_SHA = '94467cc84fef454fd38706fe22596065bf3deab6e45e3514e8aeae5111db6523'
ARCHIVE_SIZE = 389502595
ABI_BLOB = 'f53c595591fb61d276865466aacccf3c9536174e'
DLLS = ('libpq.dll', 'libcrypto-3-x64.dll', 'libssl-3-x64.dll', 'libintl-9.dll', 'libiconv-2.dll')
PINS = {'libcrypto-3-x64.dll': '0b1bf0b23e707603423b64cae878ab1cd857510c29a25962178d50238da556ae',
        'libssl-3-x64.dll': 'e6c3f067007fc31b0737e6bbbf6d6b51082a4c2e7df49ecd648a63bff06d6dbe'}
MAX_DLL = 64 * 1024 * 1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha_stream(f):
    h = hashlib.sha256()
    while block := f.read(1024 * 1024):
        h.update(block)
    return h.hexdigest()


def pe_exports(data):
    """Read named exports of a PE32+ AMD64 DLL; reject ambiguous/out-of-file RVAs."""
    def u(fmt, pos):
        require(0 <= pos <= len(data) - struct.calcsize(fmt), 'PE_BOUNDS')
        return struct.unpack_from(fmt, data, pos)[0]
    require(data[:2] == b'MZ', 'DOS_MAGIC')
    p = u('<I', 60)
    require(data[p:p+4] == b'PE\0\0', 'PE_MAGIC')
    require(u('<H', p+4) == 0x8664, 'NOT_AMD64')
    n = u('<H', p+6)
    optlen = u('<H', p+20)
    require(u('<H', p+22) & 0x2000, 'NOT_DLL')
    opt = p+24
    require(0 < n <= 96 and optlen >= 120 and u('<H', opt) == 0x20b, 'PE_HEADER')
    require(u('<I', opt+108) >= 1, 'NO_EXPORT_DIRECTORY')
    exp, size = u('<I', opt+112), u('<I', opt+116)
    require(exp and size >= 40, 'NO_EXPORT_DIRECTORY')
    sections = []
    for i in range(n):
        s = opt+optlen+i*40
        v, va, raw, ptr = (u('<I', s+j) for j in (8,12,16,20))
        require(ptr+raw <= len(data), 'SECTION_BOUNDS')
        sections.append((va, max(v,raw), raw, ptr))
    def offset(rva, count):
        hits = [(va, raw, ptr) for va, span, raw, ptr in sections if va <= rva < va+span]
        require(len(hits) == 1, 'AMBIGUOUS_OR_MISSING_RVA')
        va, raw, ptr = hits[0]
        require(rva-va+count <= raw, 'RVA_RAW_BOUNDS')
        return ptr+rva-va, ptr+raw
    d, _ = offset(exp,40)
    functions, names = u('<I',d+20), u('<I',d+24)
    require(0 < names <= functions <= 65536, 'EXPORT_COUNT')
    ftab,_ = offset(u('<I',d+28),functions*4)
    ntab,_ = offset(u('<I',d+32),names*4)
    otab,_ = offset(u('<I',d+36),names*2)
    result = {}
    for i in range(names):
        start,end = offset(u('<I',ntab+i*4),1)
        stop = data.find(b'\0',start,min(end,start+4096))
        require(stop > start, 'EXPORT_NAME_BOUNDS')
        name = data[start:stop].decode('ascii')
        require(name not in result, 'DUPLICATE_EXPORT_NAME')
        ordinal = u('<H',otab+i*2)
        require(ordinal < functions, 'EXPORT_ORDINAL')
        target = u('<I',ftab+ordinal*4)
        require(target != 0, 'NULL_EXPORT')
        offset(target,1)
        result[name] = 'forwarded' if exp <= target < exp+size else 'direct'
    return result



# Both normal and delay import directories are needed; imported modules are
# not loaded here. Windows API-set and host DLL resolution remain separate.
def pe_imports(data):
    def u(fmt, pos):
        require(0 <= pos <= len(data)-struct.calcsize(fmt), 'IMPORT_BOUNDS')
        return struct.unpack_from(fmt,data,pos)[0]
    require(data[:2]==b'MZ','DOS_MAGIC')
    p=u('<I',60)
    require(data[p:p+4]==b'PE\0\0' and u('<H',p+4)==0x8664,'NOT_AMD64_PE')
    opt=p+24; optlen=u('<H',p+20); n=u('<H',p+6)
    require(0<n<=96 and optlen>=112 and u('<H',opt)==0x20b,'IMPORT_HEADER')
    count=u('<I',opt+108)
    require(count<=16 and optlen>=112+count*8,'IMPORT_DIRECTORY_COUNT')
    sections=[]
    for i in range(n):
        s=opt+optlen+i*40
        v,va,raw,ptr=(u('<I',s+j) for j in (8,12,16,20))
        require(ptr+raw<=len(data),'IMPORT_SECTION_BOUNDS')
        sections.append((va,max(v,raw),raw,ptr))
    def loc(rva,size):
        hits=[(va,raw,ptr) for va,span,raw,ptr in sections if va<=rva<va+span]
        require(len(hits)==1,'IMPORT_RVA_AMBIGUOUS_OR_MISSING')
        va,raw,ptr=hits[0]
        require(rva-va+size<=raw,'IMPORT_RVA_RAW_BOUNDS')
        return ptr+rva-va,ptr+raw
    def cstr(rva):
        a,b=loc(rva,1); end=data.find(b'\0',a,min(b,a+4096))
        require(end>a,'IMPORT_STRING_BOUNDS')
        return data[a:end].decode('ascii')
    def thunks(rva):
        require(rva!=0,'IMPORT_THUNK_MISSING')
        a,b=loc(rva,8); symbols=[]
        for i in range(min((b-a)//8,65536)):
            x=u('<Q',a+i*8)
            if not x:return symbols
            if x>>63:
                require(x & 0x7fffffffffff0000 == 0,'IMPORT_ORDINAL_RESERVED')
                symbols.append({'ordinal':x&0xffff})
            else:
                require(x<=0xffffffff,'IMPORT_NAME_RVA')
                loc(x,2); symbols.append({'name':cstr(x+2)})
        raise ValueError('IMPORT_THUNK_UNTERMINATED')
    rows=[]
    for index,width,kind in ((1,20,'normal'),(13,32,'delay')):
        if index>=count:continue
        rva,size=u('<I',opt+112+8*index),u('<I',opt+116+8*index)
        if not rva and not size:continue
        require(rva and width<=size<=width*4096 and size%width==0,'IMPORT_DIRECTORY_SIZE')
        a,_=loc(rva,size); terminated=False
        for i in range(size//width):
            v=struct.unpack_from('<'+'I'*(width//4),data,a+i*width)
            if not any(v):terminated=True;break
            if kind=='normal': name_rva,table=v[3],v[0] or v[4]
            else:
                require(v[0]==1,'DELAY_IMPORT_NOT_RVA')
                name_rva,table=v[1],v[4]
            name=cstr(name_rva)
            require(name.lower().endswith('.dll') and all(c.isascii() and (c.isalnum() or c in '._-') for c in name) and '..' not in name,'IMPORT_MODULE_NAME')
            rows.append({'kind':kind,'module':name.casefold(),'symbols':thunks(table)})
        require(terminated,'IMPORT_DIRECTORY_UNTERMINATED')
    return rows


def static_closure(rows):
    pending=[]; matched=0; host=set(); edges=[]
    for source,row in rows.items():
        for entry in row['imports']:
            target=entry['module']; internal=target in rows
            edges.append({'source':source,'target':target,'kind':entry['kind'],'internal':internal})
            if not internal:
                host.add(target);continue
            for sym in entry['symbols']:
                name=sym.get('name')
                if name is not None and rows[target]['exports'].get(name)=='direct':matched+=1
                else:pending.append({'source':source,'target':target,'symbol':sym,'reason':'ORDINAL_FORWARD_OR_MISSING'})
    return {'internal_direct_matches':matched,'internal_unresolved':pending,'external_modules_unresolved':sorted(host),'edges':edges,'host_resolution':'NOT_RUN','status':'HOLD' if pending or host else 'PASS_INTERNAL_ONLY'}


def inventory(z, pins=PINS):
    by_name = {}
    for info in z.infolist():
        by_name.setdefault(info.filename.replace('\\','/').casefold(), []).append(info)
    rows = {}
    for name in DLLS:
        member = 'pgsql/bin/'+name
        matches = by_name.get(member.casefold(), [])
        require(len(matches) == 1 and matches[0].filename == member, 'MISSING_OR_AMBIGUOUS: '+member)
        info = matches[0]
        mode = (info.external_attr >> 16) & 0xffff
        require(not info.is_dir() and stat.S_IFMT(mode) in (0,stat.S_IFREG), 'NOT_REGULAR: '+member)
        require(0 < info.file_size <= MAX_DLL, 'DLL_SIZE: '+member)
        with z.open(info) as f:
            data = f.read(MAX_DLL+1)
        require(len(data) == info.file_size, 'DLL_LENGTH: '+member)
        digest = hashlib.sha256(data).hexdigest()
        require(name not in pins or digest == pins[name], 'DLL_HASH_MISMATCH: '+member)
        exports = pe_exports(data)
        rows[name] = {'bytes':len(data),'sha256':digest,'machine':'AMD64','exports':exports,'imports':pe_imports(data)}
    return rows


def required_symbols(path):
    require(path.is_file() and not path.is_symlink(), 'ABI_REVIEW_MISSING_OR_LINK')
    raw = path.read_bytes()
    require(len(raw) <= 1024*1024, 'ABI_REVIEW_TOO_LARGE')
    blob = hashlib.sha1(('blob %d\0'%len(raw)).encode()+raw).hexdigest()
    require(blob == ABI_BLOB, 'ABI_REVIEW_BLOB_MISMATCH')
    names = json.loads(raw)['static_export_check']['required_symbols']
    require(len(names) == len(set(names)) == 118, 'ABI_SYMBOL_COUNT')
    return names


def compare(rows, names):
    exports = rows['libpq.dll']['exports']
    missing = sorted(set(names)-set(exports))
    forwarded = sorted(n for n in names if exports.get(n) == 'forwarded')
    return {'required':len(names),'direct_match':len(names)-len(missing)-len(forwarded),
            'missing':missing,'forwarded':forwarded}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--abi-review',type=Path,required=True)
    args=p.parse_args()
    report={'status':'HOLD','authenticode':'NOT_RUN','recursive_imports':'NOT_RUN','runtime_abi':'NOT_RUN','license_security':'HOLD','install':False,'dll_load':False,'db_create':False,'actual_pg':'0/13 NOT_RUN'}
    try:
        names=required_symbols(args.abi_review)
        require(args.archive.is_file() and not args.archive.is_symlink(),'ARCHIVE_MISSING_OR_LINK')
        with args.archive.open('rb') as f:
            require(f.seek(0,2)==ARCHIVE_SIZE,'ARCHIVE_SIZE_MISMATCH')
            f.seek(0)
            require(sha_stream(f)==ARCHIVE_SHA,'ARCHIVE_HASH_MISMATCH')
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                rows=inventory(z)
        report['archive_sha256']=ARCHIVE_SHA
        report['dlls']={k:{**{a:b for a,b in v.items() if a!='exports'},'export_count':len(v['exports'])} for k,v in rows.items()}
        report['required_exports']=compare(rows,names)
        report['static_import_closure']=static_closure(rows)
        report['recursive_imports']='STATIC_FIVE_DLL_REVIEW_ONLY_HOST_UNRESOLVED'
        require(report['required_exports']['direct_match']==118,'REQUIRED_EXPORT_HOLD')
        report['status']='PASS_STATIC_BYTES_AND_NAMES_ONLY'
    except (OSError,ValueError,KeyError,TypeError,struct.error,zipfile.BadZipFile,RuntimeError) as exc:
        report['error']=str(exc)
    print(json.dumps(report,indent=2))
    return 0 if report['status']=='PASS_STATIC_BYTES_AND_NAMES_ONLY' else 1


if __name__=='__main__':
    sys.exit(main())
