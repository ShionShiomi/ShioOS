#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Off-device only: present one pre-verified, immutable disk to a generic guest."""
import argparse,hashlib,importlib.util,lzma,re,stat,subprocess,time,signal
from pathlib import Path
base=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location("m27builder",base/"build.py");b=importlib.util.module_from_spec(s);s.loader.exec_module(b)
R="bd109962c9414b141e9cbf3739cd73aaf01fe752e5653c771d2079ee156a023b"
K="ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
I="05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    a=argparse.ArgumentParser();a.add_argument("qemu");a.add_argument("root",type=Path);a.add_argument("generic_kernel",type=Path);a.add_argument("generic_initrd",type=Path);a.add_argument("stage1",type=Path);a.add_argument("log_directory",type=Path);args=a.parse_args()
    check=b.check
    for p,v in ((args.root,R),(args.generic_kernel,K),(args.generic_initrd,I)):
        check(not p.is_symlink() and p.is_file() and sha(p)==v,"input digest mismatch")
    check(args.stage1.is_file() and not args.stage1.is_symlink(),"missing built M27 initramfs")
    args.log_directory.mkdir(exist_ok=False)
    raw=subprocess.check_output(["zstd","-dc",args.generic_initrd]);i=0;mods=[]
    while i+110<=len(raw) and raw[i:i+6]==b"070701":
        head=[int(raw[i+6+n:i+14+n],16) for n in range(0,104,8)];i+=110
        name=raw[i:i+head[11]-1].decode();i=(i+head[11]+3)&~3
        data=raw[i:i+head[6]];i=(i+head[6]+3)&~3
        if name.endswith("/fs/overlayfs/overlay.ko.xz"):mods.append(lzma.decompress(data))
        if name=='TRAILER!!!':break
    check(len(mods)==1,"cannot find exact generic overlay module in official initrd")
    fixture=b.gz(b.pack([("test-overlay.ko",stat.S_IFREG|0o444,0,0,mods[0]),("test-bootstrap",stat.S_IFREG|0o755,0,0,b"#!/bin/busybox sh\n/bin/busybox insmod /test-overlay.ko || exit 3\nexec /init\n")]))
    init=args.log_directory/"test-only.cpio.gz";init.write_bytes(args.stage1.read_bytes()+fixture)
    serial=args.log_directory/"serial.txt"
    cmdline="rdinit=/test-bootstrap console=ttyAMA0,115200n8 shio.test=ro-m26 shio.rootdev=/dev/vda fstab=no systemd.gpt_auto=0 systemd.unit=poweroff.target systemd.show_status=1"
    argv=[args.qemu,"-machine","virt","-accel","tcg","-cpu","max","-smp","3","-m","2048","-nodefaults","-no-user-config","-no-reboot","-nic","none","-display","none","-monitor","none","-serial","file:"+str(serial),"-drive","if=none,format=raw,readonly=on,id=disk,file="+str(args.root),"-device","virtio-blk-pci,drive=disk","-kernel",str(args.generic_kernel),"-initrd",str(init),"-append",cmdline]
    print("one read-only guest disk; no networking",flush=True)
    proc=subprocess.Popen(argv)
    try:
        deadline=time.monotonic()+200
        while proc.poll() is None and time.monotonic()<deadline:
            time.sleep(.5)
            text=serial.read_text(errors="replace") if serial.exists() else ""
            if "SHIO_STAGE1_STOP=" in text or "Kernel panic - not syncing" in text:break
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait(timeout=15)
    text=serial.read_text(errors="replace")
    check(sha(args.root)==R,"read-only backing changed")
    check("/dev/fd/" not in text or "No such file or directory" not in "\n".join(x for x in text.splitlines() if "/dev/fd/" in x),"NixOS /dev/fd process substitution failed")
    checks=["SHIO_STAGE1=started","ro without journal","SHIO_STAGE1=M26-matched-read-only","SHIO_STAGE1=exec-M26-init-ram-overlay","<<< NixOS Stage 2 >>>","running activation script","systemd[1]: systemd 262.2 running","All filesystems unmounted.","reboot: Power down"]
    prev=-1
    for n in checks:
        pos=text.find(n,prev+1)
        print(n,pos,flush=True);check(pos>prev,"missing ordered stage: "+n);prev=pos
    print("OFFLINE_REFERENCE_HANDOFF=PASS")
if __name__=="__main__":main()
