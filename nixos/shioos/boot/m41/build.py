#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build offline, unsigned YLP single-system candidate. Only regular file inputs/outputs."""
import argparse, ctypes, ctypes.util, hashlib, json, os, runpy, stat, struct, zipfile, zlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
RAW_SHA="069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17"
RAW_SIZE=2677014528
M38_SHA="857cba0e3c1765490a19863ece5a25fe86cd07f76b1744434ba5a52274f417d4"
BOOT_SHA="2f9e100deb0db6e29913431ffced035bfa15542cf57f4bb5262bf53caba6d9e0"
KERNEL_SHA="b5a03127d25e5d9c60dad0155072123d75ad4a9d34e5183f81fe7dbd5dc2288e"
BB_SHA="7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34"
USERDATA_SIZE=484997857280
BOOT_LIMIT=100663296
INIT_LIMIT=8388608
MAX_DOWNLOAD=805306368
PAGE=4096
CMD=b"shio.install=ylp-single-v1 fstab=no systemd.gpt_auto=0"
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(x): return hashlib.sha256(x).hexdigest()
def file_sha(p):
    need(p.is_file() and not p.is_symlink(),"expect regular file")
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def pad(x): return x+b"\0"*(-len(x)%PAGE)
def v4(k,r,cmd=b""):
    need(len(cmd)<1536 and b"\0" not in cmd,"bad boot cmdline")
    h=b"ANDROID!"+struct.pack("<9I",len(k),len(r),0,1584,0,0,0,0,4)+cmd.ljust(1536,b"\0")+b"\0"*4
    need(len(h)==1584,"v4 header")
    return pad(h)+pad(k)+pad(r)
def sparse(raw,out):
    # AOSP sparse v1.0, RAW and explicit zero FILL only (no DONT_CARE).
    # Coalesce blocks, cap raw chunk at 16 MiB. Record full decoded CRC and SHA.
    zero=bytes(PAGE); nchunk=0; blocks=0; crc=0; digest=hashlib.sha256()
    with raw.open("rb") as f, out.open("xb+") as g:
        g.write(bytes(28)); buf=bytearray(); kind=None; count=0
        def flush():
            nonlocal nchunk,buf,kind,count
            if count:
                data=bytes(buf) if kind==0xCAC1 else b"\0"*4
                g.write(struct.pack("<HHII",kind,0,count,12+len(data)));g.write(data)
                nchunk+=1;buf.clear();count=0
        while (batch:=f.read(16<<20)):
            need(len(batch)%PAGE==0,"unaligned source")
            crc=zlib.crc32(batch,crc);digest.update(batch)
            for i in range(0,len(batch),PAGE):
                b=batch[i:i+PAGE];t=0xCAC2 if b==zero else 0xCAC1
                if kind!=t or count==4096: flush();kind=t
                count+=1;blocks+=1
                if kind==0xCAC1: buf.extend(b)
        flush()
        need(blocks*PAGE==RAW_SIZE and digest.hexdigest()==RAW_SHA,"root source identity")
        g.seek(0);g.write(struct.pack("<I4H4I",0xed26ff3a,1,0,28,12,PAGE,blocks,nchunk,crc))
    # Independent streaming decode into SHA/CRC, not a VM or physical boot test.
    h=hashlib.sha256();c=0;total=0
    with out.open("rb") as f:
        magic,maj,minor,hs,cs,bs,tb,tc,expected=struct.unpack("<I4H4I",f.read(28))
        need((magic,maj,minor,hs,cs,bs,tb,tc)==(0xed26ff3a,1,0,28,12,PAGE,blocks,nchunk),"sparse header")
        for _ in range(tc):
            t,res,n,size=struct.unpack("<HHII",f.read(12));need(res==0 and 0<n<=4096,"sparse chunk")
            if t==0xCAC1:
                need(size==12+n*PAGE,"raw length");data=f.read(n*PAGE);need(len(data)==n*PAGE,"truncated raw")
            elif t==0xCAC2:
                need(size==16 and f.read(4)==bytes(4),"zero fill");data=zero*n
            else: raise ValueError("unexpected sparse chunk type")
            total+=len(data);h.update(data);c=zlib.crc32(data,c)
        need(f.read(1)==b"" and total==RAW_SIZE and h.hexdigest()==RAW_SHA and c==expected,"sparse readback mismatch")
    return dict(expanded_bytes=total,expanded_sha256=h.hexdigest(),crc32=f"{c:08x}",chunks=nchunk,sparse_bytes=out.stat().st_size,sha256=file_sha(out),within_single_usb_download=out.stat().st_size<=MAX_DOWNLOAD)
def lz4_legacy(raw):
    need(len(raw)<8<<20,"one block")
    lib=ctypes.CDLL(ctypes.util.find_library("lz4"))
    lib.LZ4_compressBound.argtypes=[ctypes.c_int];lib.LZ4_compressBound.restype=ctypes.c_int
    lib.LZ4_compress_HC.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int];lib.LZ4_compress_HC.restype=ctypes.c_int
    lib.LZ4_decompress_safe.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int];lib.LZ4_decompress_safe.restype=ctypes.c_int
    dst=ctypes.create_string_buffer(lib.LZ4_compressBound(len(raw)));n=lib.LZ4_compress_HC(raw,dst,len(raw),len(dst),12)
    need(n>0,"compression failed")
    block=dst.raw[:n];out=ctypes.create_string_buffer(len(raw))
    need(lib.LZ4_decompress_safe(block,out,n,len(out))==len(raw) and out.raw==raw,"lz4 readback")
    return b"\x02\x21\x4c\x18"+struct.pack("<I",n)+block
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("m38","root","busybox","out"): p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--debugfs",default="debugfs");a=p.parse_args()
    need(not a.out.exists(),"new output directory required")
    need(file_sha(a.m38)==M38_SHA,"wrong M38 archive")
    with zipfile.ZipFile(a.m38) as z:
        old=z.read("ShioOS-M38-boot-split-NOT-FOR-FLASH.bin")
        copyright_text=z.read("BUSYBOX-COPYRIGHT")
    need(sha(old)==BOOT_SHA,"wrong M38 split boot")
    k=old[PAGE:PAGE+24539648];need(sha(k)==KERNEL_SHA,"wrong exact M33 kernel")
    need(v4(k,b"")==old,"unexpected original boot layout")
    bb=a.busybox.read_bytes();need(sha(bb)==BB_SHA,"wrong BusyBox")
    need(runpy.run_path(str(ROOT/"m35/verify_root.py"))["check"](a.root,a.debugfs)["raw_sha256"]==RAW_SHA,"wrong root")
    init=(HERE/"init").read_bytes()
    pack=runpy.run_path(str(ROOT/"m27/build.py"))["pack"]
    check_cpio=runpy.run_path(str(ROOT/"m35/build.py"))["cpio_check"]
    rows=[(n,stat.S_IFDIR|0o755,0,0,b"") for n in ("bin","dev","proc","sys","run","newroot")]
    rows += [("dev/console",stat.S_IFCHR|0o600,5,1,b""),("dev/null",stat.S_IFCHR|0o666,1,3,b""),("bin/busybox",stat.S_IFREG|0o755,0,0,bb),("init",stat.S_IFREG|0o755,0,0,init)]
    raw=pack(rows);members=check_cpio(raw,rows);rd=lz4_legacy(raw)
    boot=v4(k,b"",CMD);init_boot=v4(b"",rd)
    # Exact structural readback and capacities from device screenshots.
    need(len(boot)<BOOT_LIMIT and len(init_boot)<INIT_LIMIT,"partition capacity")
    need(boot[44:1580].rstrip(b"\0")==CMD and boot[PAGE:PAGE+len(k)]==k,"boot bytes")
    need(init_boot[PAGE:PAGE+len(rd)]==rd,"init_boot bytes")
    a.out.mkdir()
    (a.out/"boot.img").write_bytes(boot);(a.out/"init_boot.img").write_bytes(init_boot)
    (a.out/"BUSYBOX-COPYRIGHT").write_bytes(copyright_text)
    s=sparse(a.root,a.out/"userdata.img")
    report={"device":"HONOR YLP-W00","slot_observed":"b","root_partition":"userdata","root_partition_observed_bytes":USERDATA_SIZE,"root":s,"initial_fs_bytes":RAW_SIZE,"source_kernel_sha256":KERNEL_SHA,"boot_cmdline":CMD.decode(),"ramdisk_members":members,"boot":{"bytes":len(boot),"sha256":sha(boot)},"init_boot":{"bytes":len(init_boot),"sha256":sha(init_boot)},"unchanged_partitions":["vendor_boot","dtbo","super","metadata","recovery","vbmeta","bootloader/firmware"],"physical_boot_verified":False,"flash_transport_verified":False,"device_written":False,"no_signature_or_security_policy_changes":True}
    (a.out/"manifest.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
