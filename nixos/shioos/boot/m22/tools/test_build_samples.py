#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fixed public-source input rejection before output generation."""
import argparse,json, pathlib,subprocess,sys,tempfile
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("official","image","initramfs","base-dtb"):
        p.add_argument("--"+arg,required=True,type=Path)
    a=p.parse_args()
    script=Path(__file__).resolve().with_name("build_samples.py")
    result=[]
    with tempfile.TemporaryDirectory(prefix="m22-input-negatives-") as d:
        t=Path(d); f=t/"corrupt.cpio"; raw=a.initramfs.read_bytes()
        f.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        bad=t/"wrong-size.cpio";bad.write_bytes(raw[1:])
        link=t/"link.cpio";link.symlink_to(a.initramfs.resolve())
        dt=t/"wrong.dtb";b=a.base_dtb.read_bytes();dt.write_bytes(b[:-1]+bytes([b[-1]^1]))
        cases=(("same-length modified ramdisk",f,a.base_dtb),("truncated ramdisk",bad,a.base_dtb),
               ("symlink instead of regular public input",link,a.base_dtb),("same-length modified separate base DTB",a.initramfs,dt))
        for i,(name,r,dtb) in enumerate(cases):
            out=t/("new-out-"+str(i));assert not out.exists()
            call=subprocess.run([sys.executable,"-IB",str(script),"--official",str(a.official),"--image",str(a.image),
                 "--initramfs",str(r),"--base-dtb",str(dtb),"--out",str(out)],capture_output=True,text=True,timeout=15)
            assert call.returncode==2 and not out.exists() and call.stdout=="",name
            result.append(name)
    print(json.dumps({"passed":result,"output_created_for_rejected_inputs":False,"device_access":False},indent=2))
if __name__=="__main__":main()
