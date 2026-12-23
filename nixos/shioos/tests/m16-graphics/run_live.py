"""Run an isolated generic ARM64 NixOS live VM; neither stock file is writable."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time

ISO_SHA = "773b45aabce9f6a5186c688a46f36cce1f402cad057921c179cadcaa8886139a"
KERNEL_SHA = "ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
INITRD_SHA = "05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
ANSI = re.compile(r"\x1b\[[0-9?;]*[A-Za-z]")
PREFIX = r"(?m)^(?:\[\s*[0-9.]+\]\s+)?(?:[A-Za-z0-9_@.-]+\[[0-9]+\]:\s+)?"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def regular(path):
    p = path.resolve(strict=True)
    check(path.is_file() and not path.is_symlink() and "," not in str(p)
          and not any(c.isspace() for c in str(p)),
          "expected regular file in a path without commas or whitespace")
    return p


def command_line(grub, kernel, ramdisk):
    cmdlines = grub.read_text().splitlines()
    for i, text in enumerate(cmdlines):
        if not re.match(r"\s*linux(?:efi)?\s+", text):
            continue
        parts = shlex.split(text)
        if not parts[1].endswith("/" + kernel.parent.name + "/Image"):
            continue
        for line in cmdlines[i+1:i+10]:
            if not re.match(r"\s*initrd(?:efi)?\s+", line):
                continue
            if not any(p.endswith("/" + ramdisk.parent.name + "/initrd") for p in shlex.split(line)[1:]):
                continue
            return [x for x in parts[2:] if not x.startswith(("console=", "$", "quiet", "splash"))]
    raise ValueError("official grub did not pair exact kernel and initrd")


def label(log):
    return ANSI.sub("", log).replace("\r", "\n")


def parse_serial(log):
    log = label(log)
    records = []
    for m in re.finditer(PREFIX + r"M15_EGL=(\{[^\n]+\})$", log):
        records.append(json.loads(m.group(1)))
    results = dict(re.findall(PREFIX + r"M15_PROBE_END=([a-z0-9-]+):([0-9]+)$", log))
    rc = re.findall(PREFIX + r"M15_MATRIX_RETURN=([0-9]+)$", log)
    desktop = re.findall(PREFIX + r"M15_DESKTOP=(\{[^\n]+\})$", log)
    return {
        "desktop": json.loads(desktop[0]) if len(desktop)==1 else None,
        "desktop_phase_markers": re.findall(PREFIX + r"M15_DESKTOP_PHASE=([a-z-]+)$", log),
        "desktop_success_marker": bool(re.search(PREFIX + "M15_CAPTURE_END=stable-same-session$",log)),
        "measurements": records, "guest_probe_exit": {k:int(v) for k,v in results.items()},
        "matrix_task_exit": int(rc[-1]) if rc else None,
        "stock_uaccess_tag_seen": bool(re.search(PREFIX + r"M15_UDMABUF_RULES=uaccess$", log)),
        "real_switch_root": bool(re.search(r"Switching root\.|Starting Switch Root\.\.\.", log)
                                 and re.search(r"Starting NixOS Activation\.\.\.", log)),
        "clean_poweroff": bool(re.search(r"reboot: Power down", log)),
    }


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("qemu", "iso", "kernel", "initrd", "grub", "m3-store", "qa", "out"):
        p.add_argument("--"+key, required=True,type=Path)
    p.add_argument("--m3-sha", required=True)
    p.add_argument("--release-iso",type=Path)
    p.add_argument("--timeout", type=int, default=295)
    p.add_argument("--vcpus", type=int, default=2)
    p.add_argument("--memory", type=int, default=2816)
    p.add_argument("--cpu-set")
    return p.parse_args()


def main():
    a = arguments()
    paths = {k:regular(getattr(a,k)) for k in ("qemu", "iso", "kernel", "initrd", "grub", "m3_store", "qa")}
    if a.release_iso:
        paths["release"] = regular(a.release_iso)
    comparisons = {k: sha(v) for k,v in paths.items() if k not in {"qemu","grub"}}
    check(comparisons["iso"] == ISO_SHA and comparisons["kernel"] == KERNEL_SHA
          and comparisons["initrd"] == INITRD_SHA and comparisons["m3_store"] == a.m3_sha,
          "pinned input failed SHA-256")
    check(2 <= a.vcpus <= 6 and 2304 <= a.memory <= 4096 and 60 <= a.timeout <= 900,
          "bounded guest resources")
    out = a.out.resolve()
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    # systemd's ordinary kernel-command-line generator only in the disposable guest.
    shell = ("export PATH=/run/current-system/sw/bin:/bin; "
             "install -d -m0755 /mnt/shio-m15 && "
             "mount -t iso9660 -o ro,nodev,nosuid LABEL=SHIO-M15-QA /mnt/shio-m15 && "
             "/mnt/shio-m15/guest-matrix.sh")
    base = command_line(paths["grub"], paths["kernel"], paths["initrd"])
    append = base + ["console=ttyAMA0,115200n8", "systemd.show_status=1",
                      "systemd.mask=serial-getty@ttyAMA0.service", "systemd.mask=getty@tty1.service",
                     "systemd.mask=autovt@tty1.service", "systemd.mask=getty.target",
                     "systemd.mask=sshd.service", "systemd.mask=systemd-timesyncd.service",
                     "systemd.unit=kernel-command-line.target",
                     "systemd.run_success_action=poweroff", "systemd.run_failure_action=poweroff",
                     'systemd.run="/bin/sh -c \'%s\'"' % shell]
    if a.release_iso:
        append += ["shio_m15_desktop=1"]
    serial = out / "serial-private.txt"
    cmd = [str(paths["qemu"]), "-no-user-config","-nodefaults","-machine","virt","-accel","tcg",
           "-cpu","max","-smp",str(a.vcpus),"-m",str(a.memory),"-display","none","-monitor","none",
           "-serial", "file:" + str(serial),"-nic","none","-no-reboot",
           "-kernel",str(paths["kernel"]),"-initrd",str(paths["initrd"]),"-append"," ".join(append)]
    disks=[("iso", "live"), ("m3_store", "m3store"), ("qa", "qa")]
    if a.release_iso:
        disks.append(("release","release"))
    for key, ident in disks:
        cmd += ["-drive",f"if=none,format=raw,readonly=on,id={ident},file={paths[key]}",
                "-device","virtio-blk-pci,drive=" + ident]
    cmd += ["-device","virtio-gpu-pci","-device","qemu-xhci","-device","usb-kbd"]
    if a.cpu_set:
        check(re.fullmatch(r"[0-9,-]+",a.cpu_set), "invalid CPU affinity")
        cmd = ["taskset","-c",a.cpu_set,*cmd]
    start = time.monotonic()
    qrc = None
    obs=[]
    with (out/"host-private.log").open("xb") as err:
        if a.release_iso:
            from qmp_capture import run, matched_clock
            qrc,obs=run(cmd,out,serial,a.timeout,err)
        else:
            try:
                c = subprocess.run(cmd, timeout=a.timeout, stdout=err, stderr=err, stdin=subprocess.DEVNULL)
                qrc = c.returncode
            except subprocess.TimeoutExpired:
                pass
    obj = parse_serial(serial.read_text(errors="replace")) if serial.is_file() else {}
    obj.update({
        "scope": "generic ARM64 QEMU virt, standard immutable NixOS Live ISO",
        "qemu_rc": qrc, "host_elapsed_seconds": round(time.monotonic()-start,3),
        "vcpus": a.vcpus, "memory_mib": a.memory,
        "all_drives_readonly": True, "host_network_to_guest": False,
        "sha_unchanged": all(sha(paths[k]) == h for k,h in comparisons.items()),
        "input_sha256": comparisons,
        "tablet_or_board_kernel": False,
    })
    if a.release_iso:
        obj["qmp_observations"]=obs
        obj["clock_pair"]=matched_clock(out,obs)
        obj["end_to_end_verified"]=bool(qrc==0 and obj.get("clean_poweroff") and obj.get("real_switch_root")
                                       and obj.get("sha_unchanged") and obj.get("matrix_task_exit")==0
                                       and obj.get("desktop_success_marker") and obj.get("desktop")
                                       and obj["clock_pair"])
    (out/"evidence.json").write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    summary = {k:obj.get(k) for k in ("qemu_rc","matrix_task_exit","guest_probe_exit","clean_poweroff","real_switch_root","sha_unchanged")}
    summary["phases"] = [dict(phase=m.get("phase"), udb=m.get("udmabuf"), seat=m.get("seat"),
                              native=m.get("native_extension"), file=m.get("kernel_sync_file"), error=m.get("probe_error"))
                         for m in obj.get("measurements",[])]
    summary["end_to_end_verified"] = obj.get("end_to_end_verified")
    print(json.dumps(summary,ensure_ascii=False,sort_keys=True))
    if qrc != 0 or obj.get("matrix_task_exit") != 0 or not obj.get("sha_unchanged") or not obj.get("clean_poweroff") or (a.release_iso and not obj.get("end_to_end_verified")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
