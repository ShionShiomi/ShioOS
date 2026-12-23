#!/usr/bin/env python3
"""Read-only AArch64 ELF debug-stripping identity check; never executes target."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct

LIMIT = 128 * 1024 * 1024

def need(condition, message):
    if not condition:
        raise ValueError(message)

def read(path):
    st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and 64 <= st.st_size <= LIMIT, 'expected bounded regular ELF')
    data=path.read_bytes()
    need(len(data)==st.st_size, 'ELF changed while reading')
    return data

def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()

def part(data, offset, size):
    need(0<=offset<=len(data) and 0<=size<=len(data)-offset,'ELF range out of bounds')
    return data[offset:offset+size]

def parse(data, elf_type=3):
    need(data[:7]==b'\x7fELF\x02\x01\x01','expected 64-bit little-endian ELF')
    typ,machine,version,entry,phoff,shoff,flags,ehsz,phsz,phnum,shsz,shnum,shstr=struct.unpack_from('<HHIQQQIHHHHHH',data,16)
    need((typ,machine,version,ehsz,phsz,shsz)==(elf_type,183,1,64,56,64),'expected observed AArch64 ELF type with normal headers')
    need(0<phnum<512 and 0<shnum<4096 and 0<shstr<shnum,'unexpected ELF table sizes')
    ph = [struct.unpack('<IIQQQQQQ',part(data,phoff+i*phsz,phsz)) for i in range(phnum)]
    sh = [struct.unpack('<IIQQQQIIQQ',part(data,shoff+i*shsz,shsz)) for i in range(shnum)]
    strings=part(data,sh[shstr][4],sh[shstr][5]);sections={}
    for s in sh[1:]:
        name_at,kind,flg,addr,off,size,link,info,align,entsize=s
        need(name_at<len(strings),'bad section name')
        end=strings.find(b'\0',name_at);need(end>=0,'unterminated section name')
        name=strings[name_at:end].decode('ascii');need(name not in sections,'duplicate section')
        payload=b'' if kind==8 else part(data,off,size)
        sections[name]=(kind,flg,addr,size,align,entsize,hash_bytes(payload))
    loads=[]
    for t,flg,off,va,pa,filesz,memsz,align in ph:
        if t==1:
            need(filesz<=memsz,'load extent mismatch')
            seg=part(data,off,filesz)
            # A loader may include the ordinary ELF header itself; make the
            # only standard strip-debug section-table-offset/count bytes
            # neutral, not any load address, code, or payload bytes.
            if elf_type==2 and off==0 and filesz>=64:
                seg=seg[:40]+b'\0'*8+seg[48:58]+b'\0'*6+seg[64:]
            loads.append((flg,off,va,pa,filesz,memsz,align,hash_bytes(seg)))
    need(loads and any((flg&1 and va<=entry<va+memsz) for flg,off,va,pa,filesz,memsz,align,digest in loads),'entry not in executable load segment')
    alloc={n:v for n,v in sections.items() if v[1]&2}
    debug=sorted(n for n in sections if n.startswith(('.debug','.zdebug')))
    return data,entry,flags,loads,alloc,debug

def verify(original, stripped, elf_type=3):
    a,b=parse(read(original),elf_type),parse(read(stripped),elf_type)
    need(a[1:5]==b[1:5],'entry, flags, allocated sections or load bytes changed')
    need(a[5] and not b[5], 'original debug sections absent or copy still contains debug')
    need(len(b[0])<len(a[0]),'copy not reduced')
    return {'schema':'shioos.m24.elf-debug-strip-verification.v1','machine':'AArch64','elf_class':64,'elf_type':'ET_DYN' if elf_type==3 else 'ET_EXEC-test',
            'original':{'bytes':len(a[0]),'sha256':hash_bytes(a[0]),'debug_sections':a[5]},
            'stripped_copy':{'bytes':len(b[0]),'sha256':hash_bytes(b[0]),'debug_sections':b[5]},
            'same_entry_flags_and_allocated_section_bytes':True,'same_load_headers_and_bytes_except_synthetic_elf_section_metadata':True,
            'actual_runtime_load_bytes_compared_directly':elf_type==3,
            'verified_load_segment_count':len(a[3]),'verified_alloc_section_count':len(a[4]),
            'target_executed':False,'physical_placement_verified':False,'device_contact':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('original',type=Path);p.add_argument('stripped',type=Path)
    p.add_argument('--synthetic-exec-test',action='store_true',help='permit ET_EXEC for harmless synthetic regression only')
    args=p.parse_args();print(json.dumps(verify(args.original,args.stripped,2 if args.synthetic_exec_test else 3),indent=2))
