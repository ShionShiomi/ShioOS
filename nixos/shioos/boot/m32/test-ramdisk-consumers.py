#!/usr/bin/env python3
"""Use ARM64 board-kernel objects, an independent host LZ4 oracle and the Linux XBC parser."""
import argparse,ctypes,ctypes.util,json,pathlib,runpy,struct,subprocess,tempfile,zipfile
a=runpy.run_path(str(pathlib.Path(__file__).with_name("audit-boot-abi.py")))
need=a["need"]; u32=a["u32"]; magic=b"\x02\x21\x4c\x18"
def reference(b):
    lib=ctypes.CDLL(ctypes.util.find_library("lz4")); dec=lib.LZ4_decompress_safe
    dec.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int];dec.restype=ctypes.c_int
    p=0;out=bytearray();dest=ctypes.create_string_buffer(8<<20)
    while p<len(b):
        if b[p:p+4]==magic:p+=4;continue
        if not b[p] and not any(b[p:p+4]):p+=1;continue
        n=u32(b,p);p+=4;need(0<n<9<<20,"bad LZ4 legacy block");blk=a["piece"](b,p,n);p+=n
        n=dec(blk,dest,n,len(dest));need(n>=0 and len(out)+n<=256<<20,"bad LZ4 data");out.extend(dest.raw[:n])
    return bytes(out)
def cpio(data):
    p=0; count=trailer=0; init=0
    while p<len(data):
        if data[p]==0:p+=1;continue
        need(data[p:p+6] in (b"070701",b"070702"),"expected Linux newc cpio");fields=[int(a["piece"](data,p+6+i*8,8),16) for i in range(13)]
        p+=110;n=fields[11];need(1<=n<=4096,"bad name length")
        name=a["piece"](data,p,n);need(name[-1:]==b"\x00","missing name terminator")
        p=a["aligned"](p+n,4);size=fields[6];a["fit"](p,size,len(data));p=a["aligned"](p+size,4)
        if name==b"TRAILER!!!\0":trailer+=1
        else:
            count+=1
            if name in (b"init\0",b"./init\0"):init+=1
    need(trailer>0 and count>0,"invalid or empty cpio")
    return {"members":count,"trailers":trailer,"top_level_init_entries":init}
def call(args,**kw):return subprocess.run(args,stderr=subprocess.DEVNULL,**kw)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("backup","qemu_aarch64","arm64_test_entry","linux_bootconfig"):p.add_argument(n)
    o=p.parse_args();run=[str(a["file"](x).resolve()) for x in (o.qemu_aarch64,o.arm64_test_entry)]
    with zipfile.ZipFile(a["file"](o.backup)) as z:
        _,init=a["os_image"](a["member"](z,"backup/init_boot_a.img",32<<20))
        _,frags,bc,bc_arg=a["vendor"](a["member"](z,"backup/vendor_boot_a.img",128<<20))
    need(bc_arg,"vendor header does not request bootconfig");need(len(frags)==1 and frags[0][0]==1,"not a single platform fragment");vendor=frags[0][1]
    def decode(b):
        r=call(run,input=b,stdout=subprocess.PIPE,check=True,timeout=60)
        ref=reference(b);need(r.stdout==ref,"kernel decoder vs independent oracle differ")
        return r.stdout
    v=decode(vendor);i=decode(init); combined=decode(vendor+init)
    need(combined==v+i,"not same decompressed sequence")
    neg=[b"not-lz4",magic+struct.pack("<I",1024)+b"x"]
    for b in neg:need(call(run,input=b,stdout=subprocess.DEVNULL,timeout=5).returncode!=0,"bad input escaped")
    with tempfile.TemporaryDirectory() as tmp:
        q=pathlib.Path(tmp);cfg=q/"bootconfig";cfg.write_bytes(bc)
        # Exercise upstream's parser/formatter without printing Android's data.
        tools=[str(a["file"](o.linux_bootconfig).resolve())]
        rows=call(tools+["-l",str(cfg)],stdout=subprocess.PIPE,check=True,timeout=5).stdout
        need(len(rows.splitlines())>0,"XBC output was empty")
        test=q/"synthetic-initrd";test.write_bytes(b"ShioOS host-only trailer validation\n")
        call(tools+["-a",str(cfg),str(test)],stdout=subprocess.DEVNULL,check=True,timeout=5)
        out=call(tools+["-l",str(test)],stdout=subprocess.PIPE,check=True,timeout=5).stdout
        need(out==rows,"XBC trailer parser differs from standalone payload")
    print(json.dumps({"arm64_kernel_objects_decoded":{"vendor_platform":cpio(v),"generic":cpio(i),
      "standard_concatenation_equals_both_outputs":True,"independent_lz4_outputs_match":True,
      "malformed_cases_rejected":len(neg)},"linux_XBC_parser":{"vendor_payload_bytes":len(bc),
      "plain_and_synthetic_initrd_trailer_match":True},"scope":"user-mode isolated decoder and host XBC parser; no kernel boot or tablet access"},indent=2,sort_keys=True))
if __name__=="__main__":main()
