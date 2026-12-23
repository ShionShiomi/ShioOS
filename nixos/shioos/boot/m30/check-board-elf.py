#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Pinned unmodified board ELF: execute two read-only preflight functions on ARM64.
No firmware, peripheral, authorization record, live lease, or writable disk present.
"""
import argparse,hashlib,io,json,pathlib,struct
from elftools.elf.elffile import ELFFile
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_PROT_READ,UC_PROT_WRITE,UC_PROT_EXEC,UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X18,UC_ARM64_REG_X30,UC_ARM64_REG_SP,UC_ARM64_REG_PC
BASE=0x40000000;SCR=BASE+0x1000000;CONTROL=SCR+0x200000;STOCK=SCR+0x400000;HALT=SCR+0x800000
SHA='c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66'
def up(n):return (n+4095)&~4095
def read(p):
    if not p.is_file() or p.stat().st_size>2097152:raise ValueError('expected a bounded regular file')
    return p.read_bytes()
def probe(elf,stock,control):
    raw=read(elf)
    if hashlib.sha256(raw).hexdigest()!=SHA:raise ValueError('unexpected board ELF/ABI')
    f=ELFFile(io.BytesIO(raw));u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);tab=f.get_section(f.header['e_shstrndx']);sec={}
    # Ignore the bare-metal .hash sh_link quirk; retain its bytes unchanged.
    for i in range(f.num_sections()):
        h=struct.unpack_from('<IIQQQQIIQQ',raw,f.header['e_shoff']+i*f.header['e_shentsize']);sec[tab.get_string(h[0])]=(i,h[3],h[4],h[5])
    syms=list(f.get_section(sec['.symtab'][0]).iter_symbols());sym={z.name:z['st_value'] for z in syms}
    u.mem_map(BASE,up(sym['__bss_end']),UC_PROT_READ|UC_PROT_WRITE)
    for n in ('.text','.text_rest','.rodata','.hash','__u_boot_list','.data','.got','.got.plt'):
        _,va,off,sz=sec[n];u.mem_write(BASE+va,raw[off:off+sz])
    for r in f.get_section(sec['.rela.dyn'][0]).iter_relocations():
        if (r['r_info_type'],r['r_info_sym'])!=(1027,0):raise ValueError('nonrelative relocation')
        u.mem_write(BASE+r['r_offset'],struct.pack('<Q',BASE+r['r_addend']))
    # No memory for hardware registers; no substitution for any original function.
    u.mem_protect(BASE,sec['.rodata'][1],UC_PROT_READ|UC_PROT_EXEC)
    u.mem_map(SCR,0x20000,UC_PROT_READ|UC_PROT_WRITE);u.mem_map(HALT,4096,UC_PROT_READ|UC_PROT_EXEC)
    for addr,p in [(STOCK,stock),(CONTROL,control)]:
        b=read(p)
        if len(b)<40 or struct.unpack_from('>II',b)!=(0xd00dfeed,len(b)):raise ValueError('bad FDT size')
        u.mem_map(addr,up(len(b)),UC_PROT_READ);u.mem_write(addr,b)
    # x18 points to the test global_data, flat tree at +16, normal .of_root=NULL.
    u.reg_write(UC_ARM64_REG_X18,SCR);u.mem_write(SCR+16,struct.pack('<Q',CONTROL));hits={}
    def hit(uc,addr,sz,n):hits[n]=hits.get(n,0)+1
    for n in ('ylp_resolve_resources','ylp_suppliers_prepare','ylp_icc_prepare','check_path','match','lists_driver_lookup_name','ylp_suppliers_get','device_probe','ylp_icc_vote'):
        addresses={z['st_value'] for z in syms if z.name==n}
        if not addresses:raise ValueError('missing '+n)
        for x in addresses:u.hook_add(UC_HOOK_CODE,hit,n,BASE+x,BASE+x)
    def call(n,args):
        for reg,x in zip((UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2),args):u.reg_write(reg,x)
        u.reg_write(UC_ARM64_REG_SP,SCR+0x20000-16);u.reg_write(UC_ARM64_REG_X30,HALT)
        u.emu_start(BASE+sym[n],HALT,count=2_000_000_000,timeout=120_000_000)
        if u.reg_read(UC_ARM64_REG_PC)!=HALT:raise RuntimeError(n+' incomplete')
        return struct.unpack('<i',struct.pack('<I',u.reg_read(UC_ARM64_REG_X0)&0xffffffff))[0]
    for addr,p in [(STOCK,stock),(CONTROL,control)]:
        if call('fdt_check_full',[addr,p.stat().st_size]):raise ValueError('malformed FDT')
    rc=call('ylp_resolve_resources',[STOCK,CONTROL,SCR+4096]);sc=call('ylp_suppliers_prepare',[SCR+4096]) if not rc else None
    if any(hits.get(n) for n in ('ylp_suppliers_get','device_probe','ylp_icc_vote')):raise RuntimeError('hardware path executed')
    return {'resolver':rc,'suppliers_prepare':sc,'calls':hits}
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('elf',type=pathlib.Path);a.add_argument('stock',type=pathlib.Path);a.add_argument('control',type=pathlib.Path);v=a.parse_args()
    r=probe(v.elf,v.stock,v.control);print(json.dumps(r,sort_keys=True));raise SystemExit(0 if r['resolver']==r['suppliers_prepare']==0 else 1)

