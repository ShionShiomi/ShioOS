#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check native U-Boot YLP ext4 read acceptance against the generated content."""
import json, pathlib, subprocess, tempfile, sys
from uuid import UUID
h=pathlib.Path(sys.argv[1]).resolve();vol=pathlib.Path(sys.argv[2]).resolve();m=json.loads(pathlib.Path(sys.argv[3]).read_text())
assert len(sys.argv)==4 and vol.is_file() and not vol.is_symlink() and vol.stat().st_size==67108864
args=[str(vol),UUID(m["fs_uuid"]).hex]
for n in ("Image","board.dtb","initramfs.cpio.gz","cmdline"):
    v=m["files"][n];args += [str(v["bytes"]),v["sha256"]]
args+=["0"]
records=[]
def run(label,a,want):
    p=subprocess.run([str(h)]+a,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=12)
    assert p.returncode==int(not want) and ("finish=1" if want else "finish=0") in p.stdout,(label,p.returncode,p.stdout)
    records.append({"case":label,"accepted":want,"result":p.stdout.strip().splitlines()[-1]})
def mutate(i,arg):
    a=args.copy();a[i]=arg;return a
run("exact-four-files",args,True)
run("different-volume-uuid",mutate(1,"00"*16),False)
for i,n in enumerate(("kernel","board-dtb","initramfs","cmdline")):
    run("wrong-"+n+"-digest",mutate(3+i*2,"ff"*32),False)
    run("wrong-"+n+"-length",mutate(2+i*2,str(int(args[2+i*2])+1)),False)
run("short-first-block-read",mutate(10,"1"),False)
run("short-late-block-read",mutate(10,"90"),False)
with tempfile.TemporaryDirectory() as td:
    b=bytearray(vol.read_bytes())
    # Ordinary independent scratch copy only; original image is opened read-only.
    b[1024+58]=0
    d=pathlib.Path(td)/"unclean.ext4";d.write_bytes(b)
    run("not-clean",mutate(0,str(d)),False)
run("original-still-accepted",args,True)
print(json.dumps(records,indent=2))
