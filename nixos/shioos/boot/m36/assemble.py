#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build transport archive of exact existing components; no device operations."""
import argparse, hashlib, json, pathlib, subprocess, zipfile, stat
P=pathlib.Path
SPECS={
 "boot":("ShioOS-M34-YLP-W00-Android-v4-BOARD-BOOT-NOT-FOR-FLASH.zip",7204013,"a2d4a676ad9f1a80929d515d1b30fd44c864e690fa2ecd6b27f17fc38940e21a"),
 "init_boot":("ShioOS-M35-M28-init_boot-v4-components-NOT-FOR-FLASH.zip",2348012,"4a1ed188a7898820e8d00af11ca5efc73aa90d677d473d2646578dbf73ff4be4"),
 "rootfs":("ShioOS-M28-aarch64-stage2-fixed-actions-NOT-FOR-FLASH.ext4.zst",492633307,"907ee0a699ebba0173b98cab4a9d54f18185d8ba0048c508fc38e4afb3e35616"),
}
RAW_SIZE=2677014528
RAW_SHA="069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17"
BOOT_MEMBER="YLP-W00-M33-Android-v4-boot.NOT-FOR-FLASH.bin"
BOOT_SHA="2f9e100deb0db6e29913431ffced035bfa15542cf57f4bb5262bf53caba6d9e0"
INIT_MEMBER="ShioOS-M35-init_boot-v4-component-NOT-FOR-FLASH.img"
INIT_SHA="0dabb015ac2876453f0b4df19547469c266d805b6f120f615147526582397d02"
def measure(stream):
    n=0; h=hashlib.sha256()
    while b:=stream.read(1024*1024):
        n+=len(b);h.update(b)
    return n,h.hexdigest()
def check(path,spec):
    if not stat.S_ISREG(path.stat().st_mode) or path.is_symlink():
        raise ValueError("expected regular file")
    with path.open("rb") as f:
        if measure(f)!=spec[1:]: raise ValueError("component identity mismatch")
def info(name):
    x=zipfile.ZipInfo(name,(2026,12,24,0,0,0))
    x.compress_type=zipfile.ZIP_STORED
    x.external_attr=0o100444<<16
    return x
def main():
    p=argparse.ArgumentParser()
    for role in SPECS: p.add_argument("--"+role,type=P,required=True)
    p.add_argument("--out",type=P,required=True)
    a=p.parse_args()
    for key,spec in SPECS.items():check(getattr(a,key),spec)
    with zipfile.ZipFile(a.boot) as z:
        with z.open(BOOT_MEMBER) as f: assert measure(f)==(24547328,BOOT_SHA)
    with zipfile.ZipFile(a.init_boot) as z:
        with z.open(INIT_MEMBER) as f: assert measure(f)==(1171456,INIT_SHA)
        r=json.loads(z.read("VERIFIED.json"))
        if r["root"]["raw_bytes"]!=RAW_SIZE or r["root"]["raw_sha256"]!=RAW_SHA or r["root_dependency_compressed_sha256"]!=SPECS["rootfs"][2]:
            raise ValueError("M35 root contract mismatch")
    # Read the existing compressed disk as a stream; do not materialize another raw file.
    with subprocess.Popen(["zstd","-qdc",str(a.rootfs)],stdout=subprocess.PIPE) as child:
        if measure(child.stdout)!=(RAW_SIZE,RAW_SHA) or child.wait()!=0:
            raise ValueError("decompressed root identity mismatch")
    manifest={"schema":"shioos-m36-offline-component-transport-v1","target":"YLP-W00","flashable":False,
       "components":{k:dict(file=x[0],bytes=x[1],sha256=x[2]) for k,x in SPECS.items()},
       "boot_member":{"file":BOOT_MEMBER,"bytes":24547328,"sha256":BOOT_SHA},
       "init_boot_member":{"file":INIT_MEMBER,"bytes":1171456,"sha256":INIT_SHA},
       "root_uncompressed":{"bytes":RAW_SIZE,"sha256":RAW_SHA,"uuid":"44444444-4444-4444-8888-888888888888"},
       "missing_verified_inputs":["legitimate device boot entry and actual runtime FDT matching board contract","compatible vendor_boot information and firmware","actual read-only root block device mapping","on-device startup and recovery"],
       "scope":"transport archive only; no flash steps, no direct boot image, no signature/authorization changes"}
    manifest_bytes=(json.dumps(manifest,indent=2,ensure_ascii=False,sort_keys=True)+"\n").encode()
    guide=(P(__file__).parent/"READ-ME-FIRST.txt").read_bytes()
    with zipfile.ZipFile(a.out,"x",allowZip64=True) as z:
        z.writestr(info("READ-ME-FIRST.txt"),guide)
        z.writestr(info("MANIFEST.json"),manifest_bytes)
        for key,spec in SPECS.items():
            with getattr(a,key).open("rb") as src,z.open(info(spec[0]),"w",force_zip64=True) as dst:
                while b:=src.read(1024*1024):dst.write(b)
    with zipfile.ZipFile(a.out) as z:
        if z.namelist()!=["READ-ME-FIRST.txt","MANIFEST.json",*(x[0] for x in SPECS.values())] or z.read("MANIFEST.json")!=manifest_bytes or z.read("READ-ME-FIRST.txt")!=guide:
            raise ValueError("bad archive readback")
        for spec in SPECS.values():
            with z.open(spec[0]) as f:
                if measure(f)!=spec[1:]: raise ValueError("bad archive member")
    with a.out.open("rb") as f: n,h=measure(f)
    print(json.dumps({"bytes":n,"sha256":h,"components_verified":3,"raw_root_stream_verified":True,"root_dependency_matches":True,"flashable":False,"hardware_boot_tested":False},indent=2))
if __name__=="__main__":main()
