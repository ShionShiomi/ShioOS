#!/usr/bin/env python3
"""Verify linked AArch64 code, persistent output buffer and actual embedded DT."""
import hashlib,json,pathlib,struct,sys
if len(sys.argv)!=2:raise SystemExit("usage: verify-linked.py KBUILD_OUTPUT")
p=pathlib.Path(sys.argv[1]);b=(p/"vmlinux").read_bytes();im=(p/"arch/arm64/boot/Image").read_bytes();dt=(p/"arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb").read_bytes()
assert b[:6]==b"\x7fELF\x02\x01" and struct.unpack_from("<H",b,18)[0]==183
shoff=struct.unpack_from("<Q",b,40)[0];ent,num,idx=struct.unpack_from("<HHH",b,58)
secs=[struct.unpack_from("<IIQQQQIIQQ",b,shoff+i*ent) for i in range(num)]
def data(sec):return b[sec[4]:sec[4]+sec[5]]
def name(buf,i):return buf[i:buf.index(0,i)].decode()
sn=data(secs[idx]); syms={}
for sec in secs:
    if sec[1]!=2:continue
    st=data(secs[sec[6]])
    for i in range(sec[4],sec[4]+sec[5],sec[9]):
        n,ty,vis,ndx,addr,size=struct.unpack_from("<IBBHQQ",b,i)
        syms[name(st,n)]=(addr,size,ndx)
def sym(n):return syms[n]
def section(n):return name(sn,secs[sym(n)[2]][0])
def get(n,length=None):
    adr,size,i=sym(n);s=secs[i];assert adr>=s[3]
    o=s[4]+adr-s[3];return b[o:o+(size if length is None else length)]
def callees(n):
    code=get(n);pc=sym(n)[0];out=[]
    for i in range(0,len(code),4):
        ins=struct.unpack_from("<I",code,i)[0]
        if ins>>26!=0b100101:continue
        d=ins&0x3ffffff
        if d&(1<<25):d-=1<<26
        out.append(pc+i+4*d)
    return out
for caller,callee in [("setup_machine_fdt","shio_ylp_prepare_fdt"),("shio_ylp_prepare_fdt","shio_ylp_compose_checked"),("shio_ylp_compose_checked","fdt_check_full")]:
    assert sym(callee)[0] in callees(caller)
start=sym("shio_ylp_board_begin")[0];end=sym("shio_ylp_board_end")[0];size=end-start;off=start-sym("_text")[0]
assert size==len(dt) and get("shio_ylp_board_begin",size)==dt and im[off:off+size]==dt
assert hashlib.sha256(dt).hexdigest()=="2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138"
assert section("shio_ylp_tree")==".bss" and sym("shio_ylp_tree")[1]==2<<20
assert section("shio_ylp_prepare_fdt")==".init.text"
assert im[56:60]==b"ARM\x64"
digest=lambda z:hashlib.sha256(z).hexdigest()
out={"linked_ARM64_calls_verified":["setup_machine_fdt -> shio_ylp_prepare_fdt","shio_ylp_prepare_fdt -> shio_ylp_compose_checked","shio_ylp_compose_checked -> fdt_check_full"],
 "embedded_public_DTB_matches_both_ELF_and_Image":True,"embedded_DTB_sha256":digest(dt),
 "persistent_buffer_section":section("shio_ylp_tree"),"persistent_buffer_bytes":sym("shio_ylp_tree")[1],
 "image_bytes":len(im),"required_runtime_bytes_in_ARM64_header":struct.unpack_from("<Q",im,16)[0],
 "image_sha256":digest(im),"config_sha256":digest((p/".config").read_bytes()),
 "checked_object_sha256":digest((p/"arch/arm64/kernel/ylp_checked.o").read_bytes()),"real_board_boot":"not performed"}
print(json.dumps(out,indent=2,sort_keys=True))
