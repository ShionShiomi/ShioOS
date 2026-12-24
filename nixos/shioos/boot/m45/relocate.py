#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Static RELATIVE relocations for the public EL1 U-Boot linker image.
Accept only explicit verified input hash, the source's exact fixed base, and
in-range standard AArch64 relative relocations. No physical access.
"""
import argparse,hashlib,io,json,pathlib,struct
from elftools.elf.elffile import ELFFile
H=lambda b:hashlib.sha256(b).hexdigest()
def need(x,m):
    if not x:raise ValueError(m)
def main():
    p=argparse.ArgumentParser();p.add_argument('elf',type=pathlib.Path);p.add_argument('expected_sha256');p.add_argument('out',type=pathlib.Path);a=p.parse_args()
    b=a.elf.read_bytes();need(H(b)==a.expected_sha256,'ELF hash mismatch')
    f=ELFFile(io.BytesIO(b));need((f.header['e_machine'],f.header['e_type'],f.little_endian)==('EM_AARCH64','ET_DYN',True),'ELF type')
    names=f.get_section(f.header['e_shstrndx']);sec={}
    for i in range(f.num_sections()):
        t=struct.unpack_from('<IIQQQQIIQQ',b,f.header['e_shoff']+i*f.header['e_shentsize']);sec[names.get_string(t[0])]=(i,t)
    sym={x.name:x['st_value'] for x in f.get_section(sec['.symtab'][0]).iter_symbols()}
    start,ce,bss,end=[sym[k] for k in ('__image_copy_start','__image_copy_end','__bss_start','__bss_end')]
    need(start==sym['ylp_armd_entry']==f.header['e_entry']==0 and ce==bss and 0<bss<end<=0xff000,'entry/copy/BSS range')
    seg,=[s for s in f.iter_segments() if s.header.p_type=='PT_LOAD']
    need(seg.header.p_vaddr==start and seg.header.p_filesz>=ce,'linked copy extent')
    m=bytearray(end);m[:ce]=seg.data()[:ce];rel=f.get_section(sec['.rela.dyn'][0]);seen=set()
    for r in rel.iter_relocations():
        o=r['r_offset'];v=r['r_addend']
        need((r['r_info_type'],r['r_info_sym'])==(1027,0) and not o%8 and o+8<=ce and o not in seen and 0<=v<end,'bad relocation')
        seen.add(o);struct.pack_into('<Q',m,o,0xc7801000+v)
    need(not any(m[bss:]),'nonzero BSS')
    with a.out.open('xb') as dst:dst.write(m)
    print(json.dumps({'elf_sha256':H(b),'module_sha256':H(m),'bytes':len(m),'copied':ce,'bss':end-bss,'relocations':len(seen)}))
if __name__=='__main__':main()
