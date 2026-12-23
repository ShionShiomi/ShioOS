"""Official NixOS ARM64 initrd to the pinned ShioOS root, generic QEMU only."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

KERNEL_SHA="ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
INITRD_SHA="05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
BOOT_SHA="3589c4b85a12ebdaffc8d446dc5e7510b9c11079361474cb2c0a40a29d22467c"
FIRMWARE_SHA="86493b7dc94bb917347116c600e7e94c12ee9b295aef990bed00a101237e0d69"
GEN=re.compile(r"/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+")
CLEAN=re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
CAP=2*1024*1024


def need(ok,what):
    if not ok:
        raise ValueError(what)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def regular(p):
    need(p.is_file() and not p.is_symlink(),"input must be a regular local file")
    q=str(p.resolve(strict=True))
    need("," not in q and "\n" not in q,"unsafe QEMU path")
    return q


def cmdline(top):
    need(GEN.fullmatch(top),"not the tested ShioOS NixOS generation")
    # root= is the standard systemd-fstab-generator option. rd.fstab=no
    # only discards the installer ISO's live-media mounts in its early boot.
    return " ".join((
        "console=ttyAMA0,115200n8","root=LABEL=YLP-ROOTFS","rootfstype=ext4","rw","rd.fstab=no",
        "init="+top+"/init","systemd.log_level=info","systemd.show_status=1",
        "systemd.unit=kernel-command-line.target","systemd.journald.forward_to_console=1",
        "systemd.mask=serial-getty@ttyAMA0.service","systemd.mask=getty@tty1.service",
        "systemd.run_success_action=poweroff","systemd.run_failure_action=poweroff",
        "systemd.mount-extra=/dev/vdb:/mnt/shio-m13:ext4:ro,nosuid,nodev",
        "systemd.run=/mnt/shio-m13/guest.sh",
    ))


def text_log(path):
    with path.open("rb") as f:
        b=f.read(CAP+1)
    need(len(b)<=CAP,"serial limit")
    return CLEAN.sub("",b.decode(errors="replace")).replace("\r","\n")


def verify_trace(raw, generation, efi_expected=False):
    pos=lambda q: next((i for i,x in enumerate(raw.splitlines()) if re.search(q,x,re.I)),None)
    events=[
        ("kernel-initramfs",r"Unpacking initramfs|Freeing initrd memory"),
        ("systemd-initrd",r"Running in initrd"),
        ("initrd-mounted-sysroot",r"Mounted (?:sysroot\.mount[^\n]*|/sysroot)"),
        ("initrd-nixos-unit-exited",r"Finished (?:initrd-nixos-activation\.service[^\n]*|NixOS Activation)"),
        ("switch-root",r"systemd\[1\]: Switching root\."),
        ("stage2-native-banner",r"<<< NixOS Stage 2 >>>"),
        ("stage2-nixos-init",r"booting system configuration "+re.escape(generation)),
        ("same-stage2",r"M13_STAGE2="+re.escape(generation)+r" root=YLP-ROOTFS kernel=6\.18\.68 isolation=lo"),
        ("same-stage2-systemd",r"M13_SYSTEMD=multi-user-active"),
        ("unprivileged-mcp",r"M13_MCP="),
        ("guest-clean-return",r"M13_GUEST_RETURN=0 phase=complete"),
        ("poweroff",r"reboot: Power down"),
    ]
    previous=-1
    for key,pattern in events:
        cur=pos(pattern)
        need(cur is not None and cur>previous,"missing or out-of-order "+key)
        previous=cur
    # Kernel printk and systemd's remitted logs can arrive in either order.
    skipped=pos(r"initrd-nixos-activation-start\[[0-9]+\]: "+re.escape(generation)+
                r"/init is not a NixOS system - not activating")
    need(skipped is not None and pos(r"Mounted /sysroot\.") < skipped <
         pos(r"systemd\[1\]: Switching root\."),"native stage2 is the recorded activation owner")
    device=pos(r"EXT4-fs \(vda\): mounted filesystem")
    need(device is not None and pos(r"Running in initrd") < device <
         pos(r"systemd\[1\]: Switching root\."),"early ext4 device not established")
    boot_opts="root=LABEL=YLP-ROOTFS rootfstype=ext4 rw rd.fstab=no init="+generation+"/init"
    need("Kernel command line:" in raw and boot_opts in raw,"root label and declared generation not selected")
    fw=re.findall(r'M13_EFI=(observed|not-observed)(?:\s|$)',raw)
    need(fw==["observed" if efi_expected else "not-observed"],"firmware mode mismatch")
    selected=re.findall(r'M13_EFI_ENTRY=([^\s]+)',raw)
    need(selected==(["shioos-test.conf"] if efi_expected else []),"standard EFI loader entry not observed")
    mk=re.findall(r'M13_MCP=(\{[^\n]{1,3072}\})',raw)
    need(len(mk)==1,"missing or repeated readback")
    x=json.loads(mk[0])
    expected=dict(uid=15008,no_new_privs=True,cap_eff=0,cap_prm=0,cap_bnd=0,mcp_tool_calls=3,
        mcp_protocol="2025-11-25",mcp_tools=["shio_desktop_evidence","shio_service_status","shio_system_summary"],
        os_id="nixos",kernel_version="6.18.68",multi_user_active=True,display_manager="not-found",
        graphics_runtime_tested=False,board_names_checked=36,board_named_modules_active=0,board_data_tree_present=False)
    need(isinstance(x,dict) and set(x)==set(expected) and all(type(x[k]) is type(v) and x[k]==v
         for k,v in expected.items()),"invalid ordinary MCP or module state")
    return dict(sequence=[k for k,_ in events],confirmed_early_mount_device="ext4 vda",standard_stage1="NixOS systemd initramfs",same_generation=generation,
                root_label="YLP-ROOTFS",root_device="guest virtio /dev/vda",stage2=x,
                nixos_activation_owner="native ShioOS stage2; initrd prepare-root not used",
                efi_observed=efi_expected,efi_bls_entry=(selected[0] if selected else None),clean_guest_shutdown=True,hardware_verified=False)


def run(a):
    for p in (a.kernel,a.initrd,a.rootfs,a.fixture):
        regular(p)
    need(60<=a.timeout<=420,"invalid cloud test budget")
    need(a.rootfs.stat().st_mode&0o222==0 and a.fixture.stat().st_mode&0o222==0,
         "original stage2 and accessory must be host read-only")
    need(len({p.resolve() for p in (a.kernel,a.initrd,a.rootfs,a.fixture,a.serial,a.evidence)})==6,
         "test paths overlap")
    need(not any(p.exists() or p.is_symlink() for p in (a.serial,a.evidence)),"test outputs already present")
    need(sha(a.kernel)==KERNEL_SHA and sha(a.initrd)==INITRD_SHA,"unrecognized official kernel/initrd pair")
    digest=sha(a.rootfs)
    need(not a.expected_root_sha or digest==a.expected_root_sha,"rootfs provenance mismatch")
    args=[str(a.qemu.resolve(strict=True)),"-no-user-config","-nodefaults","-machine","virt","-accel","tcg",
          "-cpu","max","-smp","4","-m","2304","-nic","none","-display","none","-monitor","none","-no-reboot",
          "-serial","file:"+str(a.serial.resolve()),
          "-drive","if=none,format=raw,snapshot=on,id=root,file="+regular(a.rootfs),"-device","virtio-blk-pci,drive=root",
          "-drive","if=none,format=raw,readonly=on,id=sidecar,file="+regular(a.fixture),"-device","virtio-blk-pci,drive=sidecar"]
    efi=a.firmware is not None
    need(efi==(a.esp is not None),"UEFI requires both generic firmware and test-only FAT directory")
    if efi:
        regular(a.firmware)
        need(sha(a.firmware)==FIRMWARE_SHA,"wrong generic EDK II firmware")
        need(a.esp.is_dir() and not a.esp.is_symlink() and a.esp.resolve()!=a.rootfs.resolve(),"invalid virtual FAT directory")
        esp=str(a.esp.resolve(strict=True))
        need("," not in esp and "\n" not in esp,"bad virtual FAT directory path")
        known={"EFI/BOOT/BOOTAA64.EFI":BOOT_SHA,"EFI/ShioTest/Image":KERNEL_SHA,
               "EFI/ShioTest/initrd":INITRD_SHA}
        for name,h in known.items():
            check=a.esp/name
            regular(check)
            need(sha(check)==h,"virtual FAT input does not match pinned asset")
        stated=a.esp/"loader/entries/shioos-test.conf"
        need(stated.is_file() and not stated.is_symlink() and stated.stat().st_size<=2048
             and stated.read_text().splitlines()[1:]==["linux /EFI/ShioTest/Image",
               "initrd /EFI/ShioTest/initrd","options "+cmdline(a.generation)],
             "wrong standard boot entry")
        need({p.relative_to(a.esp).as_posix() for p in a.esp.rglob("*") if p.is_file()}==
             set(known)|{"loader/loader.conf","loader/entries/shioos-test.conf"},
             "unexpected file in virtual boot directory")
        # EDK II and systemd-boot are the only providers of kernel/initramfs
        # in this case. Do not supply -kernel/-initrd/-append to QEMU.
        args+=["-bios",regular(a.firmware),"-drive","if=none,format=raw,readonly=on,id=esp,file=fat:ro:"+esp,
               "-device","virtio-blk-pci,drive=esp,bootindex=1"]
    else:
        args+=["-kernel",regular(a.kernel),"-initrd",regular(a.initrd),"-append",cmdline(a.generation)]
    err=a.serial.with_name(a.serial.name+".qemu-stderr.log")
    need(not err.exists() and not err.is_symlink(),"existing QEMU error file")
    started=time.monotonic()
    with err.open("xb") as f:
        res=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=f,timeout=a.timeout)
    need(res.returncode==0,"QEMU did not power off cleanly")
    need(sha(a.rootfs)==digest,"original ext4 changed")
    result=verify_trace(text_log(a.serial),a.generation,efi_expected=efi)
    if efi:
        result.update(virtual_firmware="pinned EDK II for QEMU virt",
                      virtual_boot_manager="systemd-boot 262.2, Boot Loader Spec Type 1",
                      firmware_sha256=FIRMWARE_SHA,boot_manager_sha256=BOOT_SHA)
    result.update(vm=("generic ARM64 QEMU virt TCG, 4 vCPU, no NIC; standard UEFI" if efi else
                      "generic ARM64 QEMU virt TCG, 4 vCPU, no NIC; direct kernel and real initrd"),
                  kernel_sha256=KERNEL_SHA,initrd_sha256=INITRD_SHA,
                  rootfs_sha256=digest,rootfs_unchanged=True,rootfs_host_readonly=True,
                  rootfs_writes_disposable_copy_on_write=True,fixture_sha256=sha(a.fixture),
                  vm_seconds=round(time.monotonic()-started,3),uefi_bootloader_verified=efi)
    with a.evidence.open("x") as f:
        json.dump(result,f,sort_keys=True,indent=2);f.write("\n")
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("qemu","kernel","initrd","rootfs","fixture","serial","evidence"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--generation",required=True)
    p.add_argument("--timeout",type=int,default=300)
    p.add_argument("--expected-root-sha")
    p.add_argument("--firmware",type=Path)
    p.add_argument("--esp",type=Path)
    try:
        run(p.parse_args())
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:
        print(type(e).__name__+": "+str(e).split("\n",1)[0],file=sys.stderr)
        sys.exit(1)
