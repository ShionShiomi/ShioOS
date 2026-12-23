#!/usr/bin/env python3
"""Read-only profile check of ordinary image files; no device, network or device-unique output."""
import argparse, hashlib, json, pathlib, stat, struct, zipfile, zlib
def need(ok,msg):
    if not ok: raise ValueError(msg)
def u32(b,o): return struct.unpack_from("<I",b,o)[0]
def u16(b,o): return struct.unpack_from("<H",b,o)[0]
def be(b,o): return struct.unpack_from(">I",b,o)[0]
def fit(start,n,size):
    need(0 <= start <= size and n <= size-start and n>=0, "field exceeds containing file")
def aligned(n,a=4096):return (n+a-1)//a*a
def file(p):
    p=pathlib.Path(p);need(stat.S_ISREG(p.lstat().st_mode),"input must be a non-symlink ordinary file");return p
def piece(b,o,n): fit(o,n,len(b));return b[o:o+n]
def member(z,n,limit):
    matches=[e for e in z.infolist() if e.filename==n]
    need(len(matches)==1 and 0<matches[0].file_size<=limit,"unexpected archive entry")
    return z.read(matches[0])
def os_image(b):
    need(b[:8]==b"ANDROID!" and u32(b,40)==4 and u32(b,20)==1584,"not boot header v4")
    k,r=u32(b,8),u32(b,12);return piece(b,4096,k),piece(b,4096+aligned(k),r)
def raw_image(b):
    need(len(b)>=4096 and b[56:60]==b"ARM\x64" and b[:2]==b"MZ","not raw ARM64 EFI Image")
    text,run,flags=struct.unpack_from("<3Q",b,8); pe=u32(b,60)
    need(len(b)<=run and flags&1==0,"invalid size or endian")
    need(piece(b,pe,4)==b"PE\0\0" and u16(b,pe+4)==0xaa64,"not AArch64 PE")
    ns=u16(b,pe+6); sz=u16(b,pe+20); opt=pe+24
    need(u16(b,opt)==0x20b and u16(b,opt+68)==10 and 1<=ns<=96,"not PE32+ EFI application")
    entry=u32(b,opt+16); sections=opt+sz; fit(sections,40*ns,len(b))
    nmatch=0
    for i in range(ns):
        off=sections+40*i; vs,rva,rs,raw=struct.unpack_from("<IIII",b,off+8)
        fit(raw,rs,len(b));nmatch+=int(bool(u32(b,off+36)&0x20000000) and rva<=entry<rva+min(vs,rs))
    need(nmatch==1,"EFI entry is not backed by executable section")
    insn=u32(b,4);need(insn>>26==5,"unexpected ARM64 direct branch")
    imm=insn&0x3ffffff; dest=4+4*(imm-(1<<26) if imm&(1<<25) else imm)
    need(64<=dest<len(b),"branch target outside Image")
    start=b.index(b"IKCFG_ST")+8
    unzip=zlib.decompressobj(31); cfg=unzip.decompress(b[start:],2*1024*1024)
    need(unzip.eof and unzip.unused_data.startswith(b"IKCFG_ED"),"bad embedded kernel config")
    def option(k): return ("CONFIG_"+k+"=y").encode() in lines
    lines=cfg.splitlines()
    return {"file_bytes":len(b),"runtime_bytes":run,"text_offset":text,"flags":flags,
            "pe_machine":"AArch64","pe_application":"EFI","pe_loader_entry_file_backed":True,
            "arm64_direct_branch_file_backed":True,"config":{k:option(k) for k in
                ("EFI_STUB","BLK_DEV_INITRD","RD_LZ4","BOOT_CONFIG","BOOT_CONFIG_FORCE","BOOT_CONFIG_EMBED")}}
def fdt_ids(b):
    need(len(b)>=40 and be(b,0)==0xd00dfeed and be(b,4)==len(b),"bad FDT")
    st,ss=be(b,8),be(b,12); strs=piece(b,ss,be(b,32)); tokens=piece(b,st,be(b,36))
    p=0; depth=0; ids=set()
    while p<len(tokens):
        t=be(tokens,p);p+=4
        if t==1:p=aligned(tokens.index(0,p)+1,4);depth+=1
        elif t==2:
            depth-=1
            if depth==0:break
        elif t==3:
            n,idx=struct.unpack_from(">II",tokens,p);p+=8
            fit(p,n,len(tokens));key=strs[idx:strs.index(0,idx)]
            if depth==1 and n>0 and key in (b"qcom,msm-id",b"qcom,board-id"):ids.add(key.decode())
            p=aligned(p+n,4)
        elif t!=4:raise ValueError("unexpected FDT token")
    return ids
def vendor(b):
    need(b[:8]==b"VNDRBOOT" and u32(b,8)==4 and u32(b,12)==4096 and u32(b,2096)==2128,"not observed vendor v4 layout")
    v,d=u32(b,24),u32(b,2100);tab,n,es,bc=struct.unpack_from("<4I",b,2112)
    need(n>0 and es==108 and n*es==tab,"unexpected ramdisk table")
    start=4096+aligned(v);blob=piece(b,start,d); t=piece(b,start+aligned(d),tab)
    bootconfig=piece(b,start+aligned(d)+aligned(tab),bc)
    trees=[];p=0
    while p<len(blob):
        need(be(blob,p)==0xd00dfeed,"unexpected DTB container");sz=be(blob,p+4);need(sz>=40,"bad DTB length")
        trees.append(fdt_ids(piece(blob,p,sz)));p+=sz
    rd=piece(b,4096,v); fragments=[]
    for i in range(n):
        size,off,typ=struct.unpack_from("<3I",t,i*es)
        frag=piece(rd,off,size);fragments.append((typ,frag))
    return trees,fragments,bootconfig,(b"bootconfig" in b[28:2076].split(b"\0",1)[0].split())
def report(backup,board,candidate):
    with zipfile.ZipFile(file(backup)) as z:
        boot,rd=os_image(member(z,"backup/boot_a.img",128<<20))
        initk,initrd=os_image(member(z,"backup/init_boot_a.img",32<<20))
        trees,frags,bc,bc_arg=vendor(member(z,"backup/vendor_boot_a.img",128<<20))
    need(not rd and not initk,"not split boot/init_boot"); magic=b"\x02\x21\x4c\x18"
    need(initrd.startswith(magic) and all(f.startswith(magic) for _,f in frags),"unexpected ramdisk encoding")
    with zipfile.ZipFile(file(board)) as z:
        prev=member(z,"components/Image",64<<20);dt=member(z,"components/kaanapali-honor-ylp-w00.dtb",2<<20)
    a,b,c=raw_image(boot),raw_image(prev),raw_image(file(candidate).read_bytes())
    keys=("text_offset","flags","pe_machine","pe_application")
    need(all(a[k]==b[k]==c[k] for k in keys),"architectural header mismatch")
    for k in ("RD_LZ4","BOOT_CONFIG"):
        need(a["config"][k] and not b["config"][k] and c["config"][k],"missing expected config change")
    need(c["file_bytes"]<=a["file_bytes"] and c["runtime_bytes"]<=a["runtime_bytes"],"exceeds reference sizes")
    need(not c["config"]["BOOT_CONFIG_FORCE"] and not c["config"]["BOOT_CONFIG_EMBED"],"unexpected forced boot config")
    ids=("qcom,board-id","qcom,msm-id")
    return {"scope":"root-after slot A backups; not active slot B, hardware execution, trust evaluation or installability",
      "stock":a,"previous_board_kernel":b,"new_board_kernel":c,"boot_v4_contains_ramdisk":False,
      "init_boot_generic_ramdisk":{"codec":"LZ4 legacy","bytes":len(initrd)},
      "vendor_platform_ramdisks":[{"table_type":t,"codec":"LZ4 legacy","bytes":len(f)} for t,f in frags],
      "vendor_bootconfig_payload_bytes":len(bc),"vendor_cmdline_requests_bootconfig":bc_arg,"vendor_base_dtb_count":len(trees),
      "vendor_base_with_both_qcom_id_props":sum(all(key in tree for key in ids) for tree in trees),
      "public_linux_dtb_root_qcom_id_props":sorted(fdt_ids(dt))}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("backup_zip","board_inputs_zip","candidate_kernel_image"):p.add_argument(name)
    a=p.parse_args()
    print(json.dumps(report(a.backup_zip,a.board_inputs_zip,a.candidate_kernel_image),indent=2,sort_keys=True))
