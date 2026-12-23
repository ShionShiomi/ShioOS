"""Genuine standard initrd + M16 passive B data + original fenced desktop acceptance."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"m16-graphics"))
from qmp_capture import run as actual_qmp, matched_clock
from run_live import label, PREFIX
from evaluate import CAPS, NATIVE

KERNEL="ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
INITRD="05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
FIRMWARE="86493b7dc94bb917347116c600e7e94c12ee9b295aef990bed00a101237e0d69"
BOOTMGR="3589c4b85a12ebdaffc8d446dc5e7510b9c11079361474cb2c0a40a29d22467c"
MODULES="705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f"
CANDIDATE="911e9d3f1aacd0346c3b9f434fb3d64266c3364e"
GEN=re.compile(r"/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+\Z")
ENTRY="shioos-test.conf"
EFI_CONFIG="default "+ENTRY+"\ntimeout 0\neditor no\n"
EFI_ASSETS={"EFI/BOOT/BOOTAA64.EFI":BOOTMGR,"EFI/ShioTest/Image":KERNEL,"EFI/ShioTest/initrd":INITRD}
HEX=re.compile(r"[a-f0-9]{64}\Z")


def check(ok, msg):
    if not ok: raise ValueError(msg)


def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def regular(p):
    check(p.is_file() and not p.is_symlink() and "," not in str(p.resolve())
          and "\n" not in str(p.resolve()),"expected only ordinary input files")
    return p.resolve(strict=True)


def boot_line(gen):
    check(GEN.fullmatch(gen),"unexpected generation")
    return " ".join(("console=ttyAMA0,115200n8","root=LABEL=YLP-ROOTFS","rootfstype=ext4","rw","rd.fstab=no",
      "init="+gen+"/init","systemd.show_status=1","systemd.unit=kernel-command-line.target",
      "systemd.mask=serial-getty@ttyAMA0.service","systemd.mask=getty@tty1.service","systemd.mask=autovt@tty1.service",
      "systemd.run_success_action=poweroff","systemd.run_failure_action=poweroff","systemd.journald.forward_to_console=1",
      "systemd.mount-extra=/dev/vdb:/mnt/shio-m17:ext4:ro,nosuid,nodev","systemd.run=/mnt/shio-m17/guest-bootstrap.sh"))


def boot_entry(gen):
    return ("title ShioOS isolated ARM64 stage-2 acceptance\nlinux /EFI/ShioTest/Image\n"
            "initrd /EFI/ShioTest/initrd\noptions "+boot_line(gen)+"\n")


def build_esp(path, gen, kernel, initrd, manager):
    paths=[regular(p) for p in (manager,kernel,initrd)]
    for p,want in zip(paths,EFI_ASSETS.values(),strict=True): check(sha(p)==want,"not official boot asset")
    path.mkdir(mode=0o700,exist_ok=False)
    for src,name in zip(paths,EFI_ASSETS,strict=True):
        final=path/name
        final.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,final)
        final.chmod(0o444)
    (path/"loader/entries").mkdir(parents=True)
    (path/"loader/loader.conf").write_text(EFI_CONFIG)
    (path/"loader/entries"/ENTRY).write_text(boot_entry(gen))
    for p in (path/"loader/loader.conf",path/"loader/entries"/ENTRY): p.chmod(0o444)


def esp_hashes(path,gen):
    files=sorted(p for p in path.rglob("*") if p.is_file())
    opts={"loader/loader.conf":EFI_CONFIG,"loader/entries/"+ENTRY:boot_entry(gen)}
    check({p.relative_to(path).as_posix() for p in files}==set(EFI_ASSETS)|set(opts),"wrong EFI options/files")
    d={f.relative_to(path).as_posix():sha(f) for f in files if not f.is_symlink()}
    check(all(d.get(k)==v for k,v in EFI_ASSETS.items()),"EFI boot asset changed")
    check(all((path/k).read_text()==v for k,v in opts.items()),"EFI boot config changed")
    return d


def early(raw, gen, mode):
    want=(
        ("official-initramfs",r"Unpacking initramfs|Freeing initrd memory"),
        ("initrd-pid1",r"systemd\[1\]: Running in initrd\."),
        ("mounted-sysroot",r"systemd\[1\]: Mounted /sysroot\."),
        ("actual-switch-root",r"systemd\[1\]: Switching root\."),
        ("stage2-banner",r"<<< NixOS Stage 2 >>>"),
        ("generation-boot",r"booting system configuration "+re.escape(gen)),
        ("active-stage2",r"M17_STAGE2="+re.escape(gen)+r" root=YLP-ROOTFS kernel=6\.18\.68 isolation=lo"),
        ("boot-mode",r"M17_BOOT_MODE="+re.escape(mode)+r"(?:\s|$)"),
    )
    times={}
    start=0
    lines=raw.splitlines()
    for phase,r in want:
        found=next((i for i in range(start,len(lines)) if re.search(r,lines[i])),None)
        check(found is not None,"missing or out-of-order boot record "+phase)
        m=re.match(r"\[\s*([0-9.]+)",lines[found])
        times[phase]=float(m.group(1)) if m else None
        start=found+1
    # The filesystem message and PID1's mount-unit message arrive on
    # separate console writers. Require both within the actual initrd interval,
    # not a historical accidental serial ordering between those two writers.
    def event(pattern):
        return next((i for i,line in enumerate(lines) if re.search(pattern,line)), -1)
    mounted=event(r"EXT4-fs \(vda\): mounted filesystem")
    check(event(r"systemd\[1\]: Running in initrd\.")<mounted<
          event(r"systemd\[1\]: Switching root\."),"no kernel report of vda mounted in actual initrd")
    t=re.match(r"\[\s*([0-9.]+)",lines[mounted])
    times["ext4-vda"]=float(t.group(1)) if t else None
    check(any("Kernel command line:" in line and boot_line(gen) in line for line in lines),
          "stock kernel did not get expected options")
    ids=re.findall(r"M13_EFI_ENTRY=([^\s]+)",raw)
    if mode=="uefi":
        check(ids==[ENTRY] and re.search(r"efi: EFI .*Debian.*EDK II",raw),"actual standard EFI selection not measured")
    else:
        check(not ids,"unexpected unrelated EFI evidence")
    return {"generation":gen,"mode":mode,"selected_BLS_entry":ids[0] if ids else None,
            "actual_official_initrd_switch":True,"guest_seconds":times,"root_dev":"vda"}


def parse_ordinary(raw):
    def collect(tag):
        vals=[]
        for m in re.finditer(PREFIX+re.escape(tag)+r"=(\{[^\n]+\})$",raw):
            vals.append(json.loads(m.group(1)))
        return vals
    boards=collect("M17_BOARD")
    egl=collect("M15_EGL")
    desk=collect("M15_DESKTOP")
    phases=re.findall(PREFIX+r"M17_DESKTOP_PHASE=([a-z-]+)$",raw)
    return boards,egl,desk,phases


def genuine_fence(o, identity):
    # Validate the complete recorded group list. Do not mask the already-installed
    # limited seatd group or pretend an unrelated socket grants readiness.
    f=o.get("kernel_sync_file",{})
    c=o.get("caps",{})
    return (o.get("uid")==o.get("gid")==15008 and o.get("groups")==identity["groups"]
        and o.get("no_new_privs") is True and set(c)==CAPS and c==identity["caps"]
        and o.get("seat",{}).get("Active")=="yes" and o.get("seat",{}).get("Seat")=="seat0"
        and o.get("seat",{}).get("Remote")=="no" and o.get("phase")=="desktop"
        and o.get("rendered") is True and not o.get("probe_error")
        and o.get("egl_platform")=="GBM/0x31d7" and o.get("egl_display_driver")=="kms_swrast"
        and str(o.get("renderer","")).startswith("llvmpipe")
        and str(o.get("gles_version","")).endswith("Mesa 26.3.1") and o.get("gbm_backend")=="drm"
        and o.get("drm_node")=="/dev/dri/card0" and o.get("drm_fd_route")=="existing-seatd-lease"
        and o.get("drm_kernel_driver")=="virtio_gpu" and o.get("drm_transport")=="virtio-pci"
        and o.get("udmabuf",{}).get("open")=="okay"
        and o.get("native_extension") is True and NATIVE in o.get("egl_display_extensions",())
        and "EGL_KHR_fence_sync" in o.get("egl_display_extensions",())
        and o.get("native_sync_created") is True and o.get("ordinary_sync_created") is False
        and type(f.get("fences_final")) is int and f["fences_final"]>0
        and f.get("status_final")==1 and f.get("pollin") is True)


def validate(raw,ew,boards,egl,desk,phases):
    check(ew["actual_official_initrd_switch"],"real stage-1 proof absent")
    check(len(boards)==2 and [b["phase"] for b in boards]==["pre","post"],"missing two same-session module checkpoints")
    check(len(egl)==1,"missing unique real GBM native-fence evidence")
    check(len(desk)==1,"missing unique real desktop proof")
    x=desk[0]
    identity=x["ordinary_identity"]
    for b in boards:
        check(b["uid"]==15008 and b["caps"]==identity["caps"] and b["no_new_privs"] is True
          and b["lookup_count"]==b["modules"]==b["dependency_rows"]==36 and b["index_files"]==14
          and b["active_release"]=="6.18.68" and b["release"]=="7.4.0-ylp-preview"
          and b["candidate"]==b["public_source"]==CANDIDATE and b["lock_sha256"]==MODULES
          and b["active_board_tree_absent"] is True and b["board_named_modules_loaded"] is False
          and b["standard_virtio_gpu_loaded"] is True and b["no_kernel_or_device_assets_in_input"] is True,
          "module state or version mismatched")
    check(identity["uid"]==identity["gid"]==15008 and identity["no_new_privs"] is True and
          set(identity["caps"])==CAPS and all(type(v) is int and v==0 for v in identity["caps"].values()) and
          len(set(identity["groups"])-{15008})==1 and identity["seat"]["Active"]=="yes" and
          identity["seat"]["Seat"]=="seat0" and identity["seat"]["Remote"]=="no","unexpected ordinary account")
    check(genuine_fence(egl[0],identity),"no genuine native sync_file on the original ordinary-user route")
    t=x["kmsg_virtual_scanout"]; pre=x["kmsg_start"]
    check(all(t[k]>pre[k]>0 for k in ("real_submissions","physical_presentations","ready_with_fence","fence_signals"))
          and t["estimated_presentations"]==0,"no sustained real fenced scanout")
    check(x["denial_observed_open_nodes"]==["/dev/dri/card0","/dev/udmabuf"]
          and x["denial_verified_egl_render_nodes"]==["/dev/dri/renderD128"],"actual Denial device readback missing")
    check(x["mcp_calls"]==3 and x["mcp_protocol"]=="2025-11-25" and x["same_compositor_peer"] is True
          and x["mode"]==[1280,800] and x["flutter_generation"]>0 and x["stable_seconds"]>=85
          and set(x["globals"])=={"wl_compositor","wl_output","wl_shm","xdg_wm_base"},"same session/MCP gate failed")
    check(phases==["real-native-fence-gate-passed","original-launcher-executed",
                   "modules-still-passive-after-desktop"],"original launcher or post-check did not finish")
    ts=("M17_STAGE2=","M17_BOARD=","M15_EGL=","M17_DESKTOP_PHASE=original-launcher-executed",
        "M15_CAPTURE_START=real-fenced-guest-KMS","M15_DESKTOP=",'"phase":"post"',
        "M15_CAPTURE_END=stable-same-session","M17_COMPLETE=multi-user-active","M17_RETURN=0","reboot: Power down")
    pos=[raw.find(x) for x in ts]
    check(min(pos)>=0 and pos==sorted(set(pos)) and
          "M17_SHIPPED_ACCOUNTS_LOCKED=1" in raw and "M17_ORIGINAL_RELEASE_BYTES=verified" in raw
          and "M17_DESKTOP_UNIT_Result=success" in raw,"same-boot evidence ordering failed")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("qemu","kernel","initrd","rootfs","payload","out"):
        p.add_argument("--"+k,required=True,type=Path)
    for n in ("firmware","bootmgr"):
        p.add_argument("--"+n,type=Path)
    p.add_argument("--generation",required=True)
    p.add_argument("--expected-root-sha",required=True)
    p.add_argument("--timeout",type=int,default=640)
    a=p.parse_args()
    root, aux, kernel, initrd,qemu=(regular(x) for x in (a.rootfs,a.payload,a.kernel,a.initrd,a.qemu))
    check(180<=a.timeout<=900 and GEN.fullmatch(a.generation) and HEX.fullmatch(a.expected_root_sha),"invalid run options")
    check(not (root.stat().st_mode & 0o222) and not (aux.stat().st_mode & 0o222),"host base files are not read-only")
    before={"kernel":sha(kernel),"initrd":sha(initrd),"rootfs":sha(root),"payload":sha(aux)}
    check((before["kernel"],before["initrd"],before["rootfs"])==(KERNEL,INITRD,a.expected_root_sha),"wrong immutable boot input")
    out=a.out.resolve()
    out.mkdir(mode=0o700,exist_ok=False)
    is_efi=a.firmware is not None or a.bootmgr is not None
    boot="uefi" if is_efi else "direct-initrd"
    firmware=None
    esp=out/"esp"
    if is_efi:
        check(a.firmware and a.bootmgr,"both official EFI assets required")
        firmware=regular(a.firmware)
        before["firmware"]=sha(firmware)
        check(before["firmware"]==FIRMWARE,"not the fixed public generic EDK II")
        build_esp(esp,a.generation,kernel,initrd,a.bootmgr)
        efi_before=esp_hashes(esp,a.generation)
    serial=out/"serial-private.txt"
    cmd=[str(qemu),"-no-user-config","-nodefaults","-machine","virt","-accel","tcg","-cpu","max",
         "-smp","6","-m","3584","-display","none","-monitor","none","-serial","file:"+str(serial),
         "-nic","none","-no-reboot","-drive","if=none,format=raw,snapshot=on,id=broot,file="+str(root),
         "-device","virtio-blk-pci,drive=broot","-drive","if=none,format=raw,readonly=on,id=qa,file="+str(aux),
         "-device","virtio-blk-pci,drive=qa","-device","virtio-gpu-pci","-device","qemu-xhci","-device","usb-tablet"]
    if is_efi:
        cmd+=["-bios",str(firmware),"-drive","if=none,format=raw,readonly=on,id=espro,file=fat:ro:"+str(esp),
              "-device","virtio-blk-pci,drive=espro,bootindex=1"]
    else:
        cmd+=["-kernel",str(kernel),"-initrd",str(initrd),"-append",boot_line(a.generation)]
    t0=time.monotonic()
    with (out/"host-private.log").open("xb") as err:
        rc,obs=actual_qmp(cmd,out,serial,a.timeout,err)
    raw=label(serial.read_text(errors="replace")) if serial.exists() else ""
    boards,egl,desk,phases=parse_ordinary(raw)
    obj={"scope":"offline generic ARM64 QEMU virt only, same full ShioOS B-type stage2, never Honor hardware",
         "input_sha256":before,"boot_mode":boot,"qemu_rc":rc,"elapsed_host_seconds":round(time.monotonic()-t0,3),
         "memory_mib":3584,"vcpus":6,"network":False,"same_session_board":boards,"measurements":egl,
         "desktop":desk[0] if len(desk)==1 else None,"phases":phases,"frames":obs,
         "physical_hardware_or_board_kernel_tested":False}
    obj["immutable_inputs"]=all(sha(p)==before[k] for k,p in {"rootfs":root,"payload":aux,
                  "kernel":kernel,"initrd":initrd}.items())
    if is_efi:
        obj["efi_fat_input_sha256"]=efi_before
        obj["immutable_inputs"]&=sha(firmware)==before["firmware"] and esp_hashes(esp,a.generation)==efi_before
    obj["clean_poweroff"]=rc==0 and "reboot: Power down" in raw
    try:
        obj["early_boot"]=early(raw,a.generation,boot)
        obj["clock_pair"]=matched_clock(out,obs)
        validate(raw,obj["early_boot"],boards,egl,desk,phases)
        check(obj["immutable_inputs"] and obj["clean_poweroff"] and obj["clock_pair"],"missing real dynamic scanout, unchanged inputs, or clean shutdown")
        obj["end_to_end_verified"]=True
    except (ValueError,KeyError,OSError) as e:
        obj["end_to_end_verified"]=False
        obj["blocker"]=str(e)
    (out/"evidence.json").write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:obj.get(k) for k in ("boot_mode","qemu_rc","clean_poweroff","phases","immutable_inputs",
         "elapsed_host_seconds","clock_pair","end_to_end_verified","blocker")},sort_keys=True))
    if not obj["end_to_end_verified"]:
        raise SystemExit(1)

if __name__=="__main__":
    main()
