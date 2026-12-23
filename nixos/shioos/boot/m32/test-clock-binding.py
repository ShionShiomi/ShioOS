#!/usr/bin/env python3
"""Read the ARM64 ELF's *real* Kbuild OF table; compare to board and composed stock GCC compatibles. No firmware writes."""
import argparse,json,pathlib,runpy,struct,subprocess,tempfile,zipfile
base=runpy.run_path(str(pathlib.Path(__file__).with_name("audit-boot-abi.py")))
need,fit,piece,be,le,align=(base[k] for k in ("need","fit","piece","be","u32","aligned"))
def matches(path):
    path=base["file"](path);b=path.read_bytes()
    need(b[:6]==b"\x7fELF\x02\x01" and struct.unpack_from("<H",b,18)[0]==183,"not AArch64 ELF")
    shoff=struct.unpack_from("<Q",b,40)[0];ent,num=struct.unpack_from("<HH",b,58)
    def section(i):
        need(i<num and ent>=64,"bad ELF section");return struct.unpack("<IIQQQQIIQQ",piece(b,shoff+i*ent,64))
    tables=[]
    for i in range(num):
        sec=section(i)
        if sec[1]!=2:continue
        st=section(sec[6]);names=piece(b,st[4],st[5])
        for pos in range(sec[4],sec[4]+sec[5],sec[9]):
            sym,info,other,ndx,value,size=struct.unpack_from("<IBBHQQ",b,pos)
            name=names[sym:names.index(0,sym)]
            if not (info&15==1 and name.endswith(b"__of__gcc_kaanapali_match_table")):continue
            ds=section(ndx);data=piece(piece(b,ds[4],ds[5]),value-ds[3],size)
            # struct of_device_id on 64-bit: name[32], type[32], compatible[128], data pointer.
            need(size>=400 and size%200==0 and data[-200:]==bytes(200),"bad OF match table")
            out=set()
            for j in range(0,size-200,200):
                rec=data[j:j+200];need(rec[:64]==bytes(64),"unexpected name/type qualifier")
                comp=rec[64:192].split(b"\0",1)[0];need(comp,"empty compatible")
                out.add(comp.decode())
            tables.append(out)
    need(len(tables)==1,"ambiguous or absent compiled match table");return tables[0]
def gcc(b):
    need(be(b,0)==0xd00dfeed and be(b,4)==len(b),"bad FDT")
    tokens=piece(b,be(b,8),be(b,36)); names=piece(b,be(b,12),be(b,32));p=0;stack=[];hits=[]
    while p<len(tokens):
        t=be(tokens,p);p+=4
        if t==1:
            e=tokens.index(0,p);stack.append(tokens[p:e]);p=align(e+1,4)
        elif t==2:stack.pop()
        elif t==3:
            n,idx=struct.unpack_from(">II",tokens,p);p+=8;val=piece(tokens,p,n);p=align(p+n,4)
            if names[idx:names.index(0,idx)]==b"compatible" and stack[-1].startswith(b"clock-controller@"):
                vs=val.rstrip(b"\0").split(b"\0")
                if any(v.startswith(b"qcom,") and v.endswith(b"-gcc") for v in vs):hits.append(set(v.decode() for v in vs))
        elif t==9:break
        elif t!=4:raise ValueError("unknown FDT token")
    need(len(hits)==1,"global clock controller isn't unique");return hits[0]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("slot_a_zip","linux_dtb","gcc_driver_object"):p.add_argument(n)
    a=p.parse_args();keys=matches(a.gcc_driver_object)
    public=gcc(base["file"](a.linux_dtb).read_bytes());need(bool(public & keys),"public tree does not match")
    with zipfile.ZipFile(base["file"](a.slot_a_zip)) as z:
        vb=base["member"](z,"backup/vendor_boot_a.img",128<<20)
        db=base["member"](z,"backup/dtbo_a.img",32<<20)
    base["vendor"](vb); vsize=le(vb,24);area=piece(vb,4096+align(vsize),le(vb,2100))
    need(be(db,0)==0xd7b7ab1e and be(db,8)==32 and be(db,12)==32 and be(db,16)==3 and be(db,28)==0,"unexpected Android DT table")
    off=be(db,20)+2*be(db,12);length,rel=struct.unpack_from(">II",db,off)
    overlay=piece(db,rel,length);need(be(overlay,0)==0xd00dfeed and b"YLP base on Canoe" in overlay,"not expected YLP product overlay")
    total=before=applied=after=unresolved=0
    with tempfile.TemporaryDirectory() as t:
        w=pathlib.Path(t);(w/"ylp.dtbo").write_bytes(overlay); pos=0
        while pos<len(area):
            n=be(area,pos+4);need(n>=40,"bad base FDT");tree=piece(area,pos,n);pos+=n
            total+=1;before+=bool(gcc(tree) & keys);(w/"base.dtb").write_bytes(tree)
            r=subprocess.run(["fdtoverlay","-i",w/"base.dtb","-o",w/"composed.dtb",w/"ylp.dtbo"],capture_output=True)
            if r.returncode:
                need(b"FDT_ERR_NOTFOUND" in r.stderr,"other composition error");unresolved+=1;continue
            applied+=1;after+=bool(gcc((w/"composed.dtb").read_bytes()) & keys)
    need((total,before,applied,after,unresolved)==(8,0,6,0,2),"snapshot or driver result changed; review")
    print(json.dumps({"compiled_driver_compatibles":sorted(keys),"public_base_matches":bool(keys&public),
        "stock_base_count":total,"stock_base_matches":before,"YLP_product_overlay_applied":applied,
        "composed_stock_matches":after,"unresolved_overlay_compositions":unresolved,
        "scope":"exact compatible membership, not running tree selection, silicon/clock equivalence or probe"},sort_keys=True,indent=2))
if __name__=="__main__":main()
