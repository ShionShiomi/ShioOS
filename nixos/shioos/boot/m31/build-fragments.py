#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Passive fixed-input fragment export for the public YLP EL1 profile, not an OEM file format.
No physical device access, first page, entry shim, selection record, install or signing operation.
"""
import argparse,hashlib,io,json,pathlib,struct,zipfile
from elftools.elf.elffile import ELFFile
H=lambda b: hashlib.sha256(b).hexdigest()
ELF='c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66';FDT='1ae75ce8594b5a2c8d3a00f9882b8cb5695da312e144e8bc87848bf8b37dd442'
# Geometry from public 0005 only. Not an OEM or measured device memory map.
REL_MODULE=0x1000;REL_CONTROL=0x100000;CONTROL_CAP=0x20000;LINK_BASE=0xc7800000+REL_MODULE
def checked(path,h,n):
    if not path.is_file() or path.stat().st_size!=n:raise ValueError('wrong input type/size')
    b=path.read_bytes()
    if H(b)!=h:raise ValueError('wrong fixed input hash')
    return b
def material(elf,dt):
    b=checked(elf,ELF,1095280);tree=checked(dt,FDT,6551)
    f=ELFFile(io.BytesIO(b))
    if (f.header['e_machine'],f.header['e_type'],f.little_endian)!=('EM_AARCH64','ET_DYN',True):raise ValueError('wrong target')
    # sh_link for the bare-metal .hash is not a conventional userspace dynsym link.
    names=f.get_section(f.header['e_shstrndx']);sec={}
    for i in range(f.num_sections()):
        t=struct.unpack_from('<IIQQQQIIQQ',b,f.header['e_shoff']+i*f.header['e_shentsize']);sec[names.get_string(t[0])]=(i,t)
    sym={x.name:x['st_value'] for x in f.get_section(sec['.symtab'][0]).iter_symbols()}
    start,copy_end,bss,end=[sym[k] for k in ('__image_copy_start','__image_copy_end','__bss_start','__bss_end')]
    if not (start==0 and bss==copy_end and 0<bss<end<=REL_CONTROL-REL_MODULE):raise ValueError('range overlap')
    seg,=[s for s in f.iter_segments() if s.header.p_type=='PT_LOAD']
    if seg.header.p_vaddr!=start or seg.header.p_filesz<copy_end:raise ValueError('missing linked copy region')
    code=bytearray(end);code[:copy_end]=seg.data()[:copy_end];rel=f.get_section(sec['.rela.dyn'][0]);visited=set()
    for r in rel.iter_relocations():
        o=r['r_offset'];add=r['r_addend']
        if (r['r_info_type'],r['r_info_sym'])!=(1027,0) or o&7 or o+8>copy_end or o in visited or not 0<=add<end:raise ValueError('not an in-range static relative pointer')
        visited.add(o);struct.pack_into('<Q',code,o,LINK_BASE+add)
    if any(code[bss:]) or struct.unpack_from('>II',tree)!=(0xd00dfeed,len(tree)) or len(tree)>CONTROL_CAP:raise ValueError('invalid BSS/control window')
    mod=bytes(code)
    meta={'profile':'public-911e9d3-EL1-passive-fragments-v1','directly_bootable':False,'source_elf_sha256':ELF,
          'records':[{'file':'module.fragment','offset':REL_MODULE,'size':len(mod),'sha256':H(mod)},{'file':'control.fdt','offset':REL_CONTROL,'size':len(tree),'sha256':FDT}],
          'module':{'linker_copy_bytes':copy_end,'zero_bss_bytes':end-bss,'relative_relocations':len(visited)},
          'absent':['enclosing firmware/installation format','first page and initial entry','authorized selection record','runtime HLOS FDT and EL1 context','hardware ownership data','Linux content volume and root filesystem']}
    return {'manifest.json':(json.dumps(meta,indent=2,sort_keys=True)+'\n').encode(),'module.fragment':mod,'control.fdt':tree}
def archive(args):
    files=material(args.input_elf,args.control)
    if args.output.exists():raise ValueError('refusing to replace an existing file')
    with zipfile.ZipFile(args.output,'x') as z:
        for name,data in files.items():
            zi=zipfile.ZipInfo(name,(2026,1,1,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o100444<<16;z.writestr(zi,data,compresslevel=9)
    with zipfile.ZipFile(args.output) as z:
        if z.namelist()!=list(files) or any(z.read(k)!=v for k,v in files.items()):raise ValueError('archive readback failed')
    print(json.dumps({'size':args.output.stat().st_size,'sha256':H(args.output.read_bytes()),'metadata':json.loads(files['manifest.json'])},sort_keys=True))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input_elf',type=pathlib.Path);p.add_argument('control',type=pathlib.Path);p.add_argument('output',type=pathlib.Path);archive(p.parse_args())

