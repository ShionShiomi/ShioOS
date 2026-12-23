#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build one true M33 board-kernel Android-v4 container offline. Never flash."""
import argparse, hashlib, json, os, pathlib, stat, struct, subprocess, sys, tempfile, zipfile
COMMIT="954bc3ead5e679005fddf3484d247f2557b3c2c9"
TAG="android-16.0.0_r4"
REPO="https://android.googlesource.com/platform/system/tools/mkbootimg"
FILES={
"mkbootimg.py":("ec2958179691a434df917cd1b6f196edaa80e31d","37d84b3d162e0bc62e36c1f4e1c63c85ea0caa9f29be023eb2f8efe006ad948c"),
"unpack_bootimg.py":("2578fce3db7dc278a52ff81de5b8cb40f1e4f74c","06b54dd9a07c5281778e29e234e76f6e3faee8bf0c904a5ef88fdee30eeed12e"),
"gki/generate_gki_certificate.py":("739c61b04a9dbd95cafa5196533e3a472c31f2d9","1bb1feec68a13da18d581aa2c631798f86f6bc10b55d587b2dd31446a0f8a203"),
"include/bootimg/bootimg.h":("67ae349583e66424e5af0a3b7a386b42b6c958e0","9adba595989e15b3343969cdc508df666e0c05d3b8a38aa362bd9945302c814e"),
}
K_BYTES=24539648
K_SHA="b5a03127d25e5d9c60dad0155072123d75ad4a9d34e5183f81fe7dbd5dc2288e"
ZIP_SHA="6403044ea7e76791645bf6c86a36b40cb5987f15ea4ed2a284a1ce3af6bdc0e3"
ZIP_BYTES=7202677
NAME="YLP-W00-M33-Android-v4-boot.NOT-FOR-FLASH.bin"
def need(v,why):
    if not v:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def local(p,n=None,limit=128<<20):
    st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and (n==st.st_size if n is not None else st.st_size<=limit),"input is not expected ordinary file")
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        q=os.fstat(f.fileno());need((q.st_dev,q.st_ino,q.st_size)==(st.st_dev,st.st_ino,st.st_size),"file identity changed")
        b=f.read(st.st_size+1)
    need(len(b)==st.st_size,"read length changed")
    return b
def verified_image(path):
    import io
    raw=local(path,ZIP_BYTES)
    need(sha(raw)==ZIP_SHA,"M33 delivery digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(set(z.namelist())=={"READ-ME-FIRST.txt","Image","SHA256SUMS"} and len(z.namelist())==3,"unexpected ZIP inputs")
        need(z.getinfo("Image").file_size==K_BYTES,"M33 kernel size mismatch")
        b=z.read("Image")
    need(len(b)==K_BYTES and sha(b)==K_SHA,"M33 kernel digest mismatch")
    need(b[56:60]==b"ARM\x64" and b[:2]==b"MZ","not expected ARM64 Image")
    return b
def parsed_header(b):
    need(len(b)>=4096 and b[:8]==b"ANDROID!","not Android boot container")
    k,ram,osv,hdr,*reserved,ver=struct.unpack_from("<9I",b,8)
    sig=struct.unpack_from("<I",b,1580)[0]
    need(ver==4 and hdr==1584 and not any(reserved),"unexpected Android v4 header")
    return {"kernel_bytes":k,"ramdisk_bytes":ram,"header_bytes":hdr,"header_version":ver,"gki_signature_bytes":sig,"empty_os_version":osv==0,"empty_cmdline":not any(b[44:1580])}
def arminfo(b):
    need(len(b)>=64 and b[56:60]==b"ARM\x64" and b[:2]==b"MZ","wrong ARM64 header")
    text_offset, runtime, flags=struct.unpack_from("<3Q",b,8)
    return {"text_offset":text_offset,"runtime_bytes":runtime,"flags":flags}
def verify_candidate(c,k):
    h=parsed_header(c)
    aligned=(len(k)+4095)//4096*4096
    need(h=={"kernel_bytes":len(k),"ramdisk_bytes":0,"header_bytes":1584,"header_version":4,"gki_signature_bytes":0,"empty_os_version":True,"empty_cmdline":True},"unexpected v4 candidate header")
    need(len(c)==4096+aligned,"trailing or truncated data")
    need(not any(c[1584:4096]),"nonzero header padding")
    need(c[4096:4096+len(k)]==k,"kernel bytes differ")
    need(not any(c[4096+len(k):]),"nonzero kernel padding")
    return h
def stock_header(path):
    # Read only the stock boot member's header/ARM64 header. Never publish
    # raw backup fields or include backup bytes in the output.
    q=path.lstat();need(stat.S_ISREG(q.st_mode) and q.st_size<128<<20,"invalid stock ZIP")
    with zipfile.ZipFile(path) as z:
        found=[x for x in z.infolist() if x.filename=="backup/boot_a.img"]
        need(len(found)==1 and found[0].file_size==96*1024*1024,"invalid A-slot stock entry")
        with z.open(found[0]) as f:
            header=f.read(4096); rawk=f.read(64)
        h=parsed_header(header)
        need(h["kernel_bytes"]==39881216 and h["ramdisk_bytes"]==0,"original snapshot not expected split format")
        return {"slot":"A (owner root-after snapshot; not current B-slot)","partition_file_bytes":found[0].file_size,"header":h,"arm64":arminfo(rawk)}
def call(script,*args):
    return subprocess.run([sys.executable,"-sEB",str(script),*map(str,args)],check=True,capture_output=True,timeout=30,env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"})
def tests(c,k):
    def mutate(o,v):
        x=bytearray(c);x[o:o+len(v)]=v;return bytes(x)
    cases={"magic":mutate(0,b"INVALID!"),"header_size":mutate(20,struct.pack("<I",1580)),"kernel_size":mutate(8,struct.pack("<I",len(k)-1)),
           "ramdisk_size":mutate(12,struct.pack("<I",1)),"version":mutate(40,struct.pack("<I",3)),
           "signature_size":mutate(1580,struct.pack("<I",1)),"nonempty_cmdline":mutate(44,b"x"),
           "header_padding":mutate(1584,b"x"),"changed_payload":mutate(4096+len(k)-1,bytes((c[4096+len(k)-1]^1,))),
           "kernel_padding":mutate(4096+len(k),b"x"),"truncated":c[:-1],"appended":c+b"x"}
    for name,b in cases.items():
        try:verify_candidate(b,k)
        except ValueError:continue
        raise ValueError("negative case accepted: "+name)
    return sorted(cases)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("official","m33-zip","stock-zip","out"):p.add_argument("--"+n,type=pathlib.Path,required=True)
    a=p.parse_args()
    verified={}
    for file,(gh,sh) in FILES.items():
        raw=local(a.official/file,limit=256<<10)
        need(sha(raw)==sh and hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==gh,"AOSP exact-source hash mismatch")
        verified[file]=raw
    k=verified_image(a.m33_zip); stock=stock_header(a.stock_zip); new_arm=arminfo(k)
    need(new_arm["runtime_bytes"]>=len(k) and new_arm["runtime_bytes"]<=stock["arm64"]["runtime_bytes"],"runtime exceeds observed stock footprint")
    need(new_arm["flags"]==stock["arm64"]["flags"] and new_arm["text_offset"]==stock["arm64"]["text_offset"],"ARM64 ABI fields differ")
    a.out.mkdir(mode=0o700);out=a.out.resolve()
    with tempfile.TemporaryDirectory(prefix="m34-",dir=out) as tmp:
        t=pathlib.Path(tmp);tool=t/"tool";tool.mkdir()
        for f,b in verified.items():
            if f.endswith(".py"):
                p=tool/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        kernel=t/"Image";kernel.write_bytes(k);first=out/NAME;second=t/"second.container"
        for n in (first,second):call(tool/"mkbootimg.py","--header_version","4","--kernel",kernel,"--output",n)
        c=local(first);need(c==local(second),"repeated build differs")
        h=verify_candidate(c,k);negative=tests(c,k)
        dest=t/"extract";dest.mkdir();call(tool/"unpack_bootimg.py","--boot_img",first,"--out",dest)
        need({x.name for x in dest.iterdir()}=={"kernel","ramdisk"},"unexpected extracted entries")
        need(local(dest/"kernel",K_BYTES)==k and local(dest/"ramdisk",0)==b"","official extraction differs")
    metadata={"scope":"Offline assembly only; no device operation, signing, verified boot acceptance or physical boot",
              "aosp":{"repo":REPO,"tag":TAG,"commit":COMMIT,"source_files_verified":len(FILES)},
              "m33_input":{"archive_sha256":ZIP_SHA,"kernel_sha256":K_SHA,"kernel_bytes":len(k),"arm64":new_arm},
              "stock_reference":stock,"candidate":{"file":NAME,"bytes":len(c),"sha256":sha(c),"header":h,"kernel_offset":4096,
                  "kernel_padding_bytes":len(c)-4096-len(k),"trailing_bytes":0,"within_observed_stock_backup_size":len(c)<stock["partition_file_bytes"]},
              "source_header_comparison":"same v4/split-kernel/no boot ramdisk, no producer-specific header copied",
              "repeat_bytes_equal":True,"official_unpack_matches_kernel_exactly":True,"official_unpack_ramdisk_empty":True,
              "independent_rejection_cases":negative,"boot_tested":False,"flashable":False}
    (out/"format-results.json").write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n")
    print(json.dumps(metadata,indent=2,sort_keys=True))
if __name__=="__main__":main()
