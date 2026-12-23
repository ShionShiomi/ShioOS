#!/usr/bin/env python3
"""Check actual board FDT compatibility, using the same C consumer as the kernel."""
import ctypes, json, pathlib, stat, struct, subprocess, sys, tempfile, zipfile
def readp(p):
    p=pathlib.Path(p);assert stat.S_ISREG(p.lstat().st_mode);return p.read_bytes()
def u32(b,o):return struct.unpack_from(">I",b,o)[0]
def le(b,o):return struct.unpack_from("<I",b,o)[0]
def dtbs(z):
    v=z.read("backup/vendor_boot_a.img")
    assert v[:8]==b"VNDRBOOT" and le(v,8)==4 and le(v,12)==4096
    off=4096+((le(v,24)+4095)&~4095); area=v[off:off+le(v,2100)]
    out=[]
    while area:
        n=u32(area,4);assert u32(area,0)==0xd00dfeed and 40<=n<=len(area)
        out.append(area[:n]);area=area[n:]
    d=z.read("backup/dtbo_a.img");assert u32(d,0)==0xd7b7ab1e and u32(d,16)==3
    off=u32(d,20)+2*u32(d,12);size=u32(d,off);start=u32(d,off+4);ov=d[start:start+size]
    assert u32(ov,0)==0xd00dfeed and b"YLP base on Canoe" in ov
    return out,ov
def parse(b):
    assert u32(b,0)==0xd00dfeed and u32(b,4)==len(b)
    st,ss,sz=(u32(b,o) for o in (8,12,36));p=st;stack=[];out={}
    while p<st+sz:
        t=u32(b,p);p+=4
        if t==1:
            e=b.index(0,p);stack.append(b[p:e].decode());out["/".join(stack) or "/"]={};p=(e+4)&~3
        elif t==2:stack.pop()
        elif t==3:
            n,i=struct.unpack_from(">II",b,p);p+=8;i+=ss;k=b[i:b.index(0,i)].decode()
            out["/".join(stack) or "/"][k]=b[p:p+n];p=(p+n+3)&~3
        elif t==9:break
        elif t!=4:raise ValueError("bad FDT token")
    return out
def clock_profile(b):
    tree=parse(b);gcc=[p for k,p in tree.items() if k.endswith("/clock-controller@100000")];assert len(gcc)==1;gcc=gcc[0]
    ufs=[p for k,p in tree.items() if k.endswith(("/ufshc@1d84000","/ufs@1d84000"))];assert len(ufs)==1;ufs=ufs[0]
    handles={u32(p["phandle"],0):p for p in tree.values() if "phandle" in p}; gh=u32(gcc["phandle"],0)
    data=ufs["clocks"];names=ufs["clock-names"].rstrip(b"\0").decode().split("\0")
    out={};i=0
    for name in names:
        h=u32(data,i);i+=4;p=handles[h];n=u32(p["#clock-cells"],0)
        vals=[u32(data,i+4*j) for j in range(n)];i+=4*n
        if h==gh:assert n==1;out[name]=vals[0]
    assert i==len(data)
    dom=ufs["power-domains"];pd=u32(dom,4) if u32(dom,0)==gh else None
    resets=ufs.get("resets");rst=u32(resets,4) if resets and u32(resets,0)==gh else None
    return {"gcc_clock_ids":out,"gcc_power_domain":pd,"gcc_reset_id":rst,"reg":gcc["reg"].hex(),"cells":[u32(gcc[k],0) for k in ("#clock-cells","#reset-cells","#power-domain-cells")]}
def run():
    if len(sys.argv)!=4:raise SystemExit("usage: test-stock.py SHARED_CONSUMER_SO OWNER_BACKUP_ZIP PUBLIC_BOARD_DTB")
    lib=ctypes.CDLL(str(pathlib.Path(sys.argv[1]).resolve()));fn=lib.shio_ylp_compose_checked
    fn.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t];fn.restype=ctypes.c_int
    board=readp(sys.argv[3])
    def verify(b):
        inp=ctypes.create_string_buffer(b);ref=ctypes.create_string_buffer(board)
        out=ctypes.create_string_buffer(2<<20)
        rc=fn(inp,len(b),ref,len(board),out,len(out))
        assert inp.raw[:-1]==b and ref.raw[:-1]==board
        return rc
    with zipfile.ZipFile(sys.argv[2]) as z:trees,ov=dtbs(z)
    base=[verify(x) for x in trees];assert all(r<0 for r in base)
    neg=[verify(b"not-a-tree"),verify(board[:30]),verify(board)]
    assert all(r<0 for r in neg)
    combos=[];skipped=0
    with tempfile.TemporaryDirectory() as p:
        p=pathlib.Path(p);(p/"product.dtbo").write_bytes(ov)
        for b in trees:
            (p/"base.dtb").write_bytes(b)
            r=subprocess.run(["fdtoverlay","-i",p/"base.dtb","-o",p/"composed.dtb",p/"product.dtbo"],capture_output=True,timeout=120)
            if r.returncode:
                assert b"FDT_ERR_NOTFOUND" in r.stderr;skipped+=1
                continue
            combos.append(readp(p/"composed.dtb"))
    comp=[verify(b) for b in combos];assert len(comp)==6 and all(r<0 for r in comp) and skipped==2
    profile=clock_profile(board); stock=clock_profile(trees[0]);assert all(clock_profile(t)==stock for t in trees)
    assert stock["reg"]==profile["reg"] and stock["cells"]==profile["cells"]==[1,1,1]
    common=set(profile["gcc_clock_ids"]) & set(stock["gcc_clock_ids"])
    different={n:[stock["gcc_clock_ids"][n],profile["gcc_clock_ids"][n]] for n in sorted(common) if stock["gcc_clock_ids"][n]!=profile["gcc_clock_ids"][n]}
    if len(different)!=6:raise ValueError("observed ID mismatch profile changed")
    # Never output OEM phandles, board names, boot arguments, or raw addresses.
    print(json.dumps({"source":"owner A slot static snapshots (not runtime attestation)",
      "stock_rejections":base,"composed_stock_rejections":comp,"unresolved_overlay":skipped,
      "truncation_bad_magic_and_public_base_negative":neg,
      "original_inputs_unchanged":True,"gcc_window_and_cell_widths_equal":True,
      "gcc_clock_ids_stock_vs_mainline":different,
      "common_unchanged_clock_ids":sorted(common-set(different)),
      "stock_only_named_gcc_clock":sorted(set(stock["gcc_clock_ids"])-set(profile["gcc_clock_ids"])),
      "ufs_power_domain_same_numeric_id":stock["gcc_power_domain"]==profile["gcc_power_domain"],
      "stock_ufs_gcc_reset_id":stock["gcc_reset_id"],"public_ufs_gcc_reset_id":profile["gcc_reset_id"],
      "no_candidate_output":True,"runtime_positive_case":"not available"},sort_keys=True,indent=2))
if __name__=="__main__":run()
