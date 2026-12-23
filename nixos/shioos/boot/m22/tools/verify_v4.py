#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only strict layout check for three fixed M22 offline Android format fixtures.

Not a loader, writer, signing tool, boot authorization check, or hardware test.
"""
import argparse, hashlib, json, stat, struct, sys
from pathlib import Path
PAGE=4096
HEADER=1584
IMAGE_SHA="908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc"
RAMDISK_SHA="9abe0a61055e7619a8fa267adb1cba5379ab53f2e6b78d462f43cebbbaa8df87"
IMAGE_SIZE=24343040
CAP=64*1024*1024
class Reject(ValueError):pass
def need(ok,why):
    if not ok:raise Reject(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def load(path):
    p=Path(path);st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=CAP,"expected bounded regular source file")
    data=p.read_bytes();need(len(data)==st.st_size,"source changed during read")
    return data
def align(n):return (n+PAGE-1)//PAGE*PAGE
def zero(b):return not any(b)

def image_header(image):
    need(len(image)>=64 and image[56:60]==b"ARM\x64","not little-endian ARM64 Image magic")
    # Unaligned or invalid lengths are not interpreted as deployment choices.
    text_offset,effective_size,flags=struct.unpack_from("<3Q",image,8)
    need(effective_size>0,"not a modern nonzero ARM64 effective Image size")
    need((flags&1)==0,"unexpected big-endian ARM64 payload")
    sizes={0:"unspecified",1:"4KiB",2:"16KiB",3:"64KiB"}
    return {"header_magic":"ARM64","file_bytes":len(image),"effective_image_size_bytes":effective_size,
            "effective_size_equals_file":effective_size==len(image),
            "effective_size_minus_file_bytes":effective_size-len(image),
            "declared_page_granule":sizes[(flags>>1)&3],"little_endian":True,
            "public_header_flags_hex":f"0x{flags:016x}",
            "note":"Image effective memory extent is not necessarily the on-disk byte length; this decoder does not choose a physical placement or prove handoff."}

def check_fixed_inputs(image,ramdisk):
    need(len(image)==IMAGE_SIZE and sha(image)==IMAGE_SHA,"original Image differs from M16/M22 lock")
    need(sha(ramdisk)==RAMDISK_SHA,"original ramdisk differs from M22 lock")
    return image_header(image)

def inspect(fixture,image,ramdisk,role):
    need(role in ("combined","split-kernel","split-ramdisk"),"unknown fixture role")
    need(len(fixture)>=PAGE and fixture[:8]==b"ANDROID!","bad v4 fixture magic/header page")
    ks,rs,osv,hs,r0,r1,r2,r3,ver=struct.unpack_from("<9I",fixture,8)
    sig,=struct.unpack_from("<I",fixture,1580)
    expected_k=image if role!="split-ramdisk" else b""
    expected_r=ramdisk if role!="split-kernel" else b""
    need(ks==len(expected_k) and rs==len(expected_r),"fixture payload size/role mismatch")
    need(hs==HEADER and ver==4,"not exact boot header v4")
    need(osv==0 and (r0,r1,r2,r3)==(0,0,0,0) and zero(fixture[44:1580]),"unexpected OS version/reserved/cmdline fields")
    need(sig==0,"unexpected signature section")
    need(zero(fixture[HEADER:PAGE]),"noncanonical header page padding")
    ko=PAGE; ro=PAGE+align(ks); end=ro+align(rs)
    need(len(fixture)==end,"fixture has trailing/missing bytes")
    need(fixture[ko:ko+ks]==expected_k and fixture[ro:ro+rs]==expected_r,"embedded payload bytes differ from original")
    need(zero(fixture[ko+ks:ro]) and zero(fixture[ro+rs:end]),"nonzero payload page padding")
    return {"role":role,"header_version":ver,"header_size":hs,"page_size":PAGE,
        "kernel_bytes":ks,"kernel_sha256":sha(expected_k) if ks else None,
        "ramdisk_bytes":rs,"ramdisk_sha256":sha(expected_r) if rs else None,
        "fixture_bytes":len(fixture),"fixture_sha256":sha(fixture),
        "os_version_zero":True,"reserved_fields_zero":True,"empty_cmdline":True,
        "signature_size_zero":True,"all_padding_zero":True,"exact_payload_extent":True,
        "no_dtb_field_or_separate_dtb_payload_in_boot_v4":True,
        "physical_handoff_or_boot_authorized":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for s in ("image","ramdisk","combined","split-kernel","split-ramdisk"):
        p.add_argument("--"+s,type=Path,required=True)
    a=p.parse_args();image=load(a.image);ramdisk=load(a.ramdisk);head=check_fixed_inputs(image,ramdisk)
    rows=[inspect(load(getattr(a,role.replace("-","_"))),image,ramdisk,role)
          for role in ("combined","split-kernel","split-ramdisk")]
    print(json.dumps({"schema":"shioos.m22.independent-v4-validation.v1","arm64_image_header":head,
          "fixed_input_hashes_verified":True,"fixtures":rows,"format_only":True,
          "device_access":False,"signature_verification":False,"deployment_authorized":False},indent=2))
if __name__=="__main__":
    try:main()
    except (OSError,ValueError,struct.error) as e:print("REJECT: "+str(e),file=sys.stderr);sys.exit(2)
