#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Test the packed data fragments and their real contained functions (not the EL1 entry).
The initial page is intentionally unmapped. No hardware or firmware access is possible.
"""
import argparse,hashlib,io,json,pathlib,struct,zipfile
from elftools.elf.elffile import ELFFile
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_PROT_READ,UC_PROT_WRITE,UC_PROT_EXEC,UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X18,UC_ARM64_REG_X30,UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_SP,UC_ARM64_REG_PC
H=lambda b:hashlib.sha256(b).hexdigest()
def checked(p,limit):
    if not p.is_file() or p.stat().st_size>limit:raise ValueError('regular bounded file required')
    return p.read_bytes()
def up(n):return (n+4095)&~4095
def validate(bundle,original,composed):
    ge=0xc7800000; scratch=0x41000000;stock=0x42000000;halt=0x44000000
    raw=checked(original,2**21);fw=checked(composed,2**21);z=checked(bundle,2**21)
    if H(raw)!='c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66':raise ValueError('wrong symbol oracle')
    with zipfile.ZipFile(io.BytesIO(z)) as a:
        if a.namelist()!=['manifest.json','module.fragment','control.fdt'] or any(i.file_size>2**20 for i in a.infolist()):raise ValueError('unexpected or oversized member')
        m=json.loads(a.read('manifest.json'));image=a.read('module.fragment');control=a.read('control.fdt')
    if m['directly_bootable'] is not False or m['source_elf_sha256']!=H(raw):raise ValueError('wrong profile')
    rows=m['records']
    for rec,data,off,name in zip(rows,[image,control],[4096,1048576],['module.fragment','control.fdt'],strict=True):
        if rec!={'file':name,'offset':off,'size':len(data),'sha256':H(data)}:raise ValueError('bad fragment layout or digest')
    if H(control)!='1ae75ce8594b5a2c8d3a00f9882b8cb5695da312e144e8bc87848bf8b37dd442' or len(control)>0x20000:raise ValueError('unapproved control bytes')
    # Independent readback from ELF section table, not the builder. No code copied from the ELF to guest RAM.
    f=ELFFile(io.BytesIO(raw));nt=f.get_section(f.header['e_shstrndx']);sections={}
    for i in range(f.num_sections()):
        q=struct.unpack_from('<IIQQQQIIQQ',raw,f.header['e_shoff']+i*f.header['e_shentsize']);sections[nt.get_string(q[0])]=(i,q)
    syms=list(f.get_section(sections['.symtab'][0]).iter_symbols());sym={x.name:x['st_value'] for x in syms}
    cut=sym['__bss_start'];base=ge+rows[0]['offset'];ctrl=ge+rows[1]['offset']
    if len(image)!=sym['__bss_end'] or any(image[cut:]) or base+len(image)>ctrl:raise ValueError('wrong linked extent')
    r=f.get_section(sections['.rela.dyn'][0]);fixed=bytearray(image[:cut]);nr=0
    for rel in r.iter_relocations():
        off=rel['r_offset'];nr+=1
        if (rel['r_info_type'],rel['r_info_sym'])!=(1027,0) or struct.unpack_from('<Q',fixed,off)[0]!=base+rel['r_addend']:raise ValueError('bad relocated word')
        # Put the original eight bytes back only in this comparison buffer.
        load,=[g for g in f.iter_segments() if g.header.p_type=='PT_LOAD']
        fileoff=load.header.p_offset+off;fixed[off:off+8]=raw[fileoff:fileoff+8]
    if fixed!=raw[load.header.p_offset:load.header.p_offset+cut]:raise ValueError('non-relocated byte changed')
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.mem_map(base,up(len(image)),UC_PROT_READ|UC_PROT_WRITE);u.mem_write(base,image)
    u.mem_protect(base,sections['.rodata'][1][3],UC_PROT_READ|UC_PROT_EXEC)
    for addr,b in [(ctrl,control),(stock,fw)]:
        u.mem_map(addr,up(len(b)),UC_PROT_READ);u.mem_write(addr,b)
    u.mem_map(scratch,0x20000,UC_PROT_READ|UC_PROT_WRITE);u.mem_map(halt,4096,UC_PROT_READ|UC_PROT_EXEC)
    u.mem_write(scratch+16,struct.pack('<Q',ctrl));u.reg_write(UC_ARM64_REG_X18,scratch);calls={}
    def hit(uc,addr,sz,name):calls[name]=calls.get(name,0)+1
    for name in ['__wrap_fdt_path_offset','ylp_resolve_resources','ylp_suppliers_prepare','ylp_icc_prepare','check_path','lists_driver_lookup_name','device_probe','ylp_armd_main','ylp_enter_linux']:
        pc=base+sym[name];u.hook_add(UC_HOOK_CODE,hit,name,pc,pc)
    def call(name,*args):
        for reg,x in zip((UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2),args):u.reg_write(reg,x)
        u.reg_write(UC_ARM64_REG_SP,scratch+0x20000-16);u.reg_write(UC_ARM64_REG_X30,halt)
        u.emu_start(base+sym[name],halt,count=2_000_000_000,timeout=120_000_000)
        if u.reg_read(UC_ARM64_REG_PC)!=halt:raise RuntimeError('call did not finish')
        return struct.unpack('<i',struct.pack('<I',u.reg_read(UC_ARM64_REG_X0)&0xffffffff))[0]
    if call('fdt_check_full',ctrl,len(control)) or call('fdt_check_full',stock,len(fw)):raise ValueError('noncanonical tree')
    rc=call('ylp_resolve_resources',stock,ctrl,scratch+4096);sc=call('ylp_suppliers_prepare',scratch+4096) if rc==0 else None
    if rc or sc or any(calls.get(k) for k in ('device_probe','ylp_armd_main','ylp_enter_linux')):raise ValueError('failed or unexpectedly active')
    return {'archive_sha256':H(z),'relocations_verified':nr,'linked_bytes_exact':True,'zero_bss_bytes':len(image)-cut,'archive_members':len(a.namelist()),'resolver':rc,'suppliers_prepare':sc,'observed_calls':calls,'first_page_mapped':False,'hardware_mapped':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('bundle',type=pathlib.Path);p.add_argument('source_elf',type=pathlib.Path);p.add_argument('stock_composed_dtb',type=pathlib.Path);v=p.parse_args()
    print(json.dumps(validate(v.bundle,v.source_elf,v.stock_composed_dtb),sort_keys=True,indent=2))

