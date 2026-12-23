"""Offline proof replay; verifies source-consistent fields and original QMP pixels."""
import argparse
from pathlib import Path
import json
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import joint

# Keep only fixed boot/identity and measurement records. Never package a complete
# systemd status stream, boot identifiers or other human/account/environment state.
BOOT = (
    r"efi: EFI v2\.7 by Debian distribution of EDK II",
    r"Kernel command line:",
    r"Unpacking initramfs|Freeing initrd memory",
    r"systemd\[1\]: .*?(?:Running in initrd\.|Mounted /sysroot\.|Switching root\.)",
    r"EXT4-fs \(vda\): mounted filesystem",
    r"<<< NixOS Stage 2 >>>",
    r"booting system configuration /nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-",
    r"M13_EFI_ENTRY=shioos-test\.conf",
    r"M17_(?:STAGE2|SHIPPED_ACCOUNTS_LOCKED|BOOT_MODE|ORIGINAL_RELEASE_BYTES|GRAPHICS|"
    r"BOARD|DESKTOP_PHASE|DESKTOP_UNIT_Result|BOOTSTRAP_PHASE|RETURN|COMPLETE)=",
    r"M15_(?:EGL|DESKTOP|CAPTURE_START|CAPTURE_END)=",
    r"reboot: Power down",
)


def sanitize(s,gen):
    text=joint.label(s)
    out=[]
    for x in text.splitlines():
        if not any(re.search(q,x) for q in BOOT): continue
        if "Kernel command line:" in x and not x.endswith("Kernel command line: "+joint.boot_line(gen)):
            continue
        # The kernel's generated ext4 UUID is not needed to bind it to virtual vda.
        if "EXT4-fs (vda): mounted filesystem" in x:
            x=x.split(" mounted filesystem",1)[0]+" mounted filesystem"
        out.append(x)
    return "\n".join(out)+"\n"


def replay(folder):
    proof=json.loads((folder/"evidence.json").read_text())
    raw=(folder/"serial-safe.txt").read_text()
    original=proof["early_boot"]
    gen=original["generation"]
    mode=proof["boot_mode"]
    early=joint.early(raw,gen,mode)
    boards,egl,desk,phases=joint.parse_ordinary(raw)
    joint.validate(raw,early,boards,egl,desk,phases)
    joint.check(early==original and egl==proof["measurements"] and boards==proof["same_session_board"]
        and desk==[proof["desktop"]] and phases==proof["phases"],"not the same serial data")
    joint.check(proof["immutable_inputs"] is True and proof["clean_poweroff"] is True and proof["qemu_rc"]==0
        and proof["network"] is False and proof["physical_hardware_or_board_kernel_tested"] is False,
        "host run metadata not accepted")
    expected=proof["clock_pair"]
    pair=[expected["before"],expected["after"]]
    joint.check(all(re.fullmatch(r"frame-[0-9]{2}\.ppm",f["path"]) and f in proof["frames"] for f in pair),
        "not the recorded real frames")
    observed=joint.matched_clock(folder,pair)
    joint.check(observed==expected,"real QMP clock gate not verified")
    return {"verified":True,"boot_mode":mode,"input_immutability_saved_record":True,
        "clock_pixels_changed":observed["changed_clock_pixels"],"modules":boards[1]["lookup_count"],
        "mcp":desk[0]["mcp_calls"],"hardware_verified":False}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("actual_report_folder",type=Path)
    a=p.parse_args()
    print(json.dumps(replay(a.actual_report_folder),sort_keys=True))
