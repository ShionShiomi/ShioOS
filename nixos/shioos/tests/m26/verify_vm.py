#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replay the off-device ARM64 system/stdio check on a disposable root snapshot."""
import argparse, hashlib, json, os, re, subprocess, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
TOP="/nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git"
KERNEL_SHA="ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
INITRD_SHA="05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def check(c,m):
    if not c:raise ValueError(m)
def verify(s):
    clean=re.sub(r"\x1b\[[0-9;?]*[A-Za-z]","",s.replace("\r",""))
    marks=["Running in initrd","Switching root.","<<< NixOS Stage 2 >>>","booting system configuration "+TOP,"SHIO_LAYER_PROBE=","SHIO_LAYER_RETURN=0 phase=complete","reboot: Power down"]
    last=-1
    for mark in marks:
        n=clean.find(mark,last+1);check(n>last,"missing or unordered: "+mark);last=n
    facts=re.findall(r'SHIO_LAYER_PROBE=(\{[^\n]+\})',clean)
    check(len(facts)==1,"missing/ambiguous workspace result")
    x=json.loads(facts[0]); expected={"architecture":"aarch64","uid":1000,"caps":0,"default_grant":False,"retained_denial":True,"sort":"apple green\npear\n","counts":{"newline_count":3,"word_count":4,"bytes":22},"files_seen":2,"watcher_revision_changed":True,"read_denied_write":True,"overwrite_denied":True,"path_escape_denied":True}
    check(json.dumps(x,sort_keys=True)==json.dumps(expected,sort_keys=True),"unexpected workspace result")
    return {"qemu_only":True,"board_boot":False,"graphical_session_tested":False,"stage2":True,"probe":x,"poweroff":True}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel",type=Path,required=True);p.add_argument("--initrd",type=Path,required=True)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--qemu",default="qemu-system-aarch64")
    p.add_argument("--mke2fs",default="mke2fs");p.add_argument("--serial",type=Path,help="optional new private test log, never publish raw")
    args=p.parse_args()
    root=args.root.absolute()
    for path in (root,args.kernel,args.initrd):check(path.is_file() and not path.is_symlink() and "," not in str(path) and "\n" not in str(path),"regular file required")
    check(sha(args.kernel)==KERNEL_SHA and sha(args.initrd)==INITRD_SHA,"wrong generic kernel or initrd")
    before=sha(root)
    check(before=="bd109962c9414b141e9cbf3739cd73aaf01fe752e5653c771d2079ee156a023b","not the verified integrated test disk")
    if args.serial:check(not args.serial.exists() and not args.serial.is_symlink(),"serial log must not exist")
    with tempfile.TemporaryDirectory(prefix="shio-layer-vm-") as temp:
        d=Path(temp); fix=d/"test.ext4";trace=(args.serial.absolute() if args.serial else d/"serial")
        with fix.open("xb") as f:f.truncate(16*2**20)
        subprocess.run([args.mke2fs,"-q","-F","-t","ext4","-L","SHIO-LAYER-TEST","-d",str(HERE/"vm"),str(fix)],check=True)
        cmd="console=ttyAMA0,115200n8 root=LABEL=YLP-ROOTFS rootfstype=ext4 rw rd.fstab=no init="+TOP+"/init systemd.log_level=info systemd.show_status=1 systemd.unit=kernel-command-line.target systemd.journald.forward_to_console=1 systemd.mask=serial-getty@ttyAMA0.service systemd.mask=getty@tty1.service systemd.run_success_action=poweroff systemd.run_failure_action=poweroff systemd.mount-extra=/dev/vdb:/mnt/shio-layer:ext4:ro,nosuid,nodev systemd.run=/mnt/shio-layer/guest.sh"
        subprocess.run([args.qemu,"-machine","virt","-accel","tcg","-cpu","max","-smp","4","-m","2304","-nodefaults","-no-user-config","-no-reboot","-nic","none","-display","none","-monitor","none","-serial","file:"+str(trace),"-drive","if=none,format=raw,snapshot=on,id=root,file="+str(root),"-device","virtio-blk-pci,drive=root","-drive","if=none,format=raw,readonly=on,id=test,file="+str(fix),"-device","virtio-blk-pci,drive=test","-kernel",str(args.kernel),"-initrd",str(args.initrd),"-append",cmd],check=True,timeout=420)
        facts=verify(trace.read_text(errors="replace"));check(sha(root)==before,"root unexpectedly changed")
        facts["root_sha256"]=before;print(json.dumps(facts,sort_keys=True))
if __name__=="__main__":main()
