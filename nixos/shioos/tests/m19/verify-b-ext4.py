"""Read-only host verification of the actual generic-only ShioOS B stage2 disk."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import stat
import struct
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
BOARD=HERE.parents[1]/"board-integration"
PASS=runpy.run_path(str(BOARD/"m16-passive.py"))
NIX=re.compile(r"/nix/store/[a-z0-9]{32}-[A-Za-z0-9._+-]+\Z")
DENIAL="f188a9d98a28c6cca012b568c8266c123ca1d5e986053edd8583d030439c683e"
ENGINE="5722e4938124ba57e65f71122d6ac9f4469c5616dcc0ecc9b649f4177435e559"


def check(ok, msg):
    if not ok:raise ValueError(msg)


def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def disk_out(debug,image,command):
    r=subprocess.run([str(debug),"-R",command,str(image)],stdin=subprocess.DEVNULL,
        capture_output=True,check=True,timeout=90)
    return r.stdout


def arm_binary(debug,image,file,known):
    s=disk_out(debug,image,"stat "+file).decode()
    check("Type: regular" in s,"not a regular released binary")
    r=disk_out(debug,image,"cat "+file)
    check(1024<len(r)<180*2**20 and r[:7]==b"\x7fELF\x02\x01\x01" and
          struct.unpack_from("<H",r,18)[0]==183,"not a real AArch64 binary")
    h=hashlib.sha256(r).hexdigest()
    check(h==known,"wrong fixed Denial binary")
    return {"sha256":h,"bytes":len(r),"machine":"AArch64"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ("rootfs","debugfs","e2fsck","report","closure","generation","os-release","module-path","denial-path","mcp-path"):
        p.add_argument("--"+x,required=True,type=Path)
    a=p.parse_args()
    root=a.rootfs
    check(root.is_file() and not root.is_symlink() and root.stat().st_mode&0o222==0
          and 700*2**20<root.stat().st_size<7*2**30,"not an immutable ordinary stage2 disk")
    check(not a.report.exists() and not a.report.is_symlink(),"report must be a new ordinary path")
    gen,modules,denial,mcp=(p.read_text().strip() for p in (a.generation,a.module_path,a.denial_path,a.mcp_path))
    for name,suffix in ((gen,"-nixos-system-ylp-w00-27.05pre-git"),(modules,"-ylp-7.4.0-inactive-module-data"),
                         (denial,"-shio-denial-0.7.6-aarch64-linux"),(mcp,"-shioctl-0.2.0")):
        check(NIX.fullmatch(name) and name.endswith(suffix),"invalid expected staged path")
    keep=set(a.closure.read_text().splitlines())
    check({gen,modules,denial,mcp}<=keep and all(NIX.fullmatch(x) for x in keep),"wrong system closure")
    with root.open("rb") as f:
        start=f.read(2048)
    check(start[510:512]!=b"\x55\xaa" and start[512:520]!=b"EFI PART" and
        start[1080:1082]==bytes.fromhex("53ef"),"expected unpartitioned ext4, not a deployable disk")
    check(subprocess.run([str(a.e2fsck),"-n","-f",str(root)],stdin=subprocess.DEVNULL,
          capture_output=True,text=True,timeout=350).returncode==0,"actual ext4 did not pass read-only fsck")
    stats=disk_out(a.debugfs,root,"stats").decode()
    check(re.search(r"(?m)^Filesystem volume name:\s+YLP-ROOTFS\s*$",stats),"wrong ext4 label")
    rr=disk_out(a.debugfs,root,"ls -p /").decode().splitlines()
    root_files={x.split("/")[5] for x in rr if x.startswith("/") and len(x.split("/"))>=6}
    expected_root={".","..","lost+found","dev","etc","init","nix","nix-path-registration",
                   "proc","run","sbin","sys","tmp","var"}
    check(root_files==expected_root,"not the bare selected stage2 profile")
    et=disk_out(a.debugfs,root,"ls -p /etc").decode().splitlines()
    etc_files={x.split("/")[5] for x in et if x.startswith("/") and len(x.split("/"))>=6}
    check(etc_files=={".","..","NIXOS","os-release"},"unexpected preactivation config or user files")
    s=disk_out(a.debugfs,root,"stat /init").decode()
    # Long ext4 symlinks have separately allocated blocks; stat only prints
    # short (fast) link destinations. debugfs cat reads the actual link bytes.
    check("Type: symlink" in s and disk_out(a.debugfs,root,"cat /init")==f"{gen}/init".encode(),
          "init does not select actual M19 generation")
    os_release=disk_out(a.debugfs,root,"cat /etc/os-release")
    check(os_release==a.os_release.read_bytes() and b"\nID=nixos\n" in b"\n"+os_release,
          "preactivation identity does not match the real generation")
    with tempfile.TemporaryDirectory(prefix="m19-readback-") as t:
        d=Path(t)
        disk_out(a.debugfs,root,"rdump "+modules+" "+str(d))
        dirs=list(d.iterdir())
        check(dirs==[d/Path(modules).name],"wrong materialized data output")
        facts=PASS["verify"](dirs[0],BOARD/"build-lock.json",BOARD/"m16-module-contract.json")
        nonreadonly=sum(bool(f.stat().st_mode&0o222) for f in dirs[0].rglob("*") if f.is_file())
        check(nonreadonly==0,"disk module data are unexpectedly writable")
        facts["write_enabled_module_files"]=nonreadonly
    check(not disk_out(a.debugfs,root,"stat /lib/modules/7.4.0-ylp-preview"),"board version found in active filesystem tree")
    deniald=arm_binary(a.debugfs,root,denial+"/bin/deniald",DENIAL)
    engine=arm_binary(a.debugfs,root,denial+"/lib/denial/flutter/lib/libflutter_engine.so",ENGINE)
    entry=disk_out(a.debugfs,root,"stat "+mcp+"/bin/shioctl").decode()
    check("Type: symlink" in entry and 'Fast link dest: "../libexec/shioos/shioctl"' in entry,
          "installed MCP launcher does not point to its fixed in-package path")
    shio=disk_out(a.debugfs,root,"cat "+mcp+"/libexec/shioos/shioctl")
    check(re.search(rb"^#!/nix/store/[a-z0-9]{32}-python3-[0-9.]+/bin/python3 -IB\n",shio) and
          100<len(shio)<1_000_000,"read-only MCP launcher missing")
    result={"scope":"generic ARM64 ShioOS B userspace disk only, not physical boot or a boot.img",
        "actual_full_ext4_verified":True,"bytes":root.stat().st_size,"sha256":sha(root),"unpartitioned_ext4":True,
        "self_contained_board_boot_image":False,"no_boot_files_at_disk_root":True,"mount_label":"YLP-ROOTFS",
        "root_reference":gen,"root_directory_entries":sorted(root_files),
        "preactivation_etc_directory_entries":sorted(etc_files),"no_live_build_state_or_home_in_image_root":True,
        "offline_e2fsck_passed":True,"preactivation_os_release_matches":True,
        "actual_passive_board_files_read_from_ext4":facts,"active_library_modules_tree_present":False,
        "release_denial_daemon":deniald,"release_flutter_engine":engine,
        "installed_shioctl_readonly_launcher_sha256":hashlib.sha256(shio).hexdigest(),
        "hardware_boot_verified":False,"MCP_runtime_verified_by_this_static_check":False,
        "display_runtime_verified_by_this_static_check":False}
    a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"verified":True,"bytes":result["bytes"],"sha256":result["sha256"],
         "modules":facts["modules"],"index_files":facts["index_files"],"scope":"actual generic ARM64 B stage2 only"},sort_keys=True))

if __name__=="__main__":
    main()
