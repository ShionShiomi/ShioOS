#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Targeted host harness for unchanged public U-Boot header parsers.

Requires exact official source/header locally. No vendor_boot is created,
accepted, or provided; never runs U-Boot, a boot command, or target code.
"""
import argparse,hashlib,json,os,re,subprocess,tempfile
from pathlib import Path
SOURCE_SHA="b3b92128b02941e6d83eb4fdd5d566cfa0be2f2998954f571351d42f6da09b6c"
HEADER_SHA="7d393506f964958b27463013e8ef74d1e856a3834cf52d56f2c4b4e105340bfb"
FIXTURES={
 "combined":("d5367d977c0a79940ff71991c4609831927cb2baf8e4bd18922ddace5e23d326",24354816,24343040,2048),
 "split-kernel":("5f6ad8bfb0de6ea1fec067418ead1c849030ad8cbedb48c9461f845ecdc6e8ca",24350720,24343040,0),
 "split-ramdisk":("05a52f2319bc29eeb814aafa74f7527757984802559cb4b145e4980fa5635810",8192,0,2048)}
NAMES=("android_boot_image_v3_v4_parse_hdr","android_boot_image_v0_v1_v2_parse_hdr",
    "android_image_get_bootimg_size","android_image_get_data",
    "is_android_vendor_boot_image_header","is_android_boot_image_header")
def need(ok,why):
 if not ok:raise ValueError(why)
def h(b):return hashlib.sha256(b).hexdigest()
def exact(p,sha,size=None):
 need(p.is_file() and not p.is_symlink() and p.stat().st_size<=64*1024*1024,"invalid bounded input")
 b=p.read_bytes();need(h(b)==sha and (size is None or len(b)==size),"input differs from fixed source/fixture")
 return b
def named_function(src,name):
    start=re.search(r"^(?:static )?(?:void|bool) "+name+r"\(",src,re.M)
    need(start is not None,"missing public parser function")
    end=re.search(r"^\}$",src[start.start():],re.M);need(end is not None,"unterminated function")
    return src[start.start():start.start()+end.end()]+"\n"

PREFIX=r'''/* Synthetic host glue; the selected functions below are unmodified from the
GPL-2.0+ public U-Boot revision; never used as a target program. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include "android_image.h"
#define ALIGN(x,a) (((x)+(a)-1)&~((a)-1))
/* No U-Boot memory map: use the host header-page pointer only. */
static ulong map_to_sysmem(const void *p) { return (ulong)(uintptr_t)p; }
static void *map_sysmem(ulong p, unsigned long n) { (void)n; return (void *)(uintptr_t)p; }
static void unmap_sysmem(const void *p) { (void)p; }
/* Prototypes for unchanged functions extracted below. */
bool is_android_boot_image_header(const void *);
bool is_android_vendor_boot_image_header(const void *);
/* No fake vendor state. This path must be unreachable in the NULL-vendor test. */
static void android_vendor_boot_image_v3_v4_parse_hdr(
 const struct andr_vnd_boot_img_hdr *hdr, struct andr_image_data *data, bool write_trailer)
{ (void)hdr; (void)data; (void)write_trailer; abort(); }
'''
SUFFIX=r'''
int main(void) {
    _Alignas(8) unsigned char header[4096];
    struct andr_image_data pure={0}, denied={0};
    u32 total=0;
    ulong base;
    if (fread(header, 1, sizeof(header), stdin) != sizeof(header)) return 10;
    if (fgetc(stdin) != EOF) return 11;
    if (!is_android_boot_image_header(header)) return 12;
    if (((struct andr_boot_img_hdr_v3 *)header)->header_version != 4) return 13;
    android_boot_image_v3_v4_parse_hdr((const struct andr_boot_img_hdr_v3 *)header,&pure);
    if (!android_image_get_bootimg_size(header,&total)) return 14;
    if (android_image_get_data(header,NULL,&denied)) return 15;
    base=map_to_sysmem(header);
    /* Report file-relative offsets only; no host/target addresses. */
    printf("RESULT %u %u %u %lu %lu %u\n",
            pure.header_version,pure.kernel_size,pure.ramdisk_size,
            pure.kernel_ptr-base,pure.ramdisk_ptr-base,total);
    return 0;
}
'''
def main():
 a=argparse.ArgumentParser(description=__doc__)
 for n in ("source","header","combined","split-kernel","split-ramdisk"):
    a.add_argument("--"+n,type=Path,required=True)
 x=a.parse_args();src=exact(x.source,SOURCE_SHA).decode("utf-8");hdr=exact(x.header,HEADER_SHA)
 functions=[named_function(src,n) for n in NAMES]
 with tempfile.TemporaryDirectory(prefix="m22-uboot-host-") as tmp:
    t=Path(tmp);(t/"linux").mkdir()
    (t/"linux/types.h").write_text("#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64; typedef unsigned long ulong;\n")
    (t/"linux/compiler.h").write_text("/* Host harness compatibility: no U-Boot compiler attributes needed. */\n")
    (t/"android_image.h").write_bytes(hdr)
    c=t/"harness.c";c.write_text(PREFIX+"\n".join(functions)+SUFFIX)
    exe=t/"harness"
    cc=subprocess.run(["gcc","-std=gnu11","-O2","-Wall","-Wextra","-Wno-pointer-sign","-I",str(t),str(c),"-o",str(exe)],capture_output=True,timeout=20)
    need(cc.returncode==0,"targeted host C harness compilation failed")
    rows=[]
    for role,(digest,size,ks,rs) in FIXTURES.items():
        specimen=exact(getattr(x,role.replace("-","_")),digest,size)
        q=subprocess.run([exe],input=specimen[:4096],capture_output=True,timeout=5)
        need(q.returncode==0 and not q.stderr,"host parser harness failed")
        lines=q.stdout.decode("ascii").splitlines()
        need(len(lines)==2 and lines[0]=="For boot header v3+ vendor boot image has to be provided","expected NULL vendor rejection absent")
        m=re.fullmatch(r"RESULT (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)",lines[1]);need(m is not None,"unexpected parser output")
        ver,k,r,ko,ro,total=map(int,m.groups())
        need((ver,k,r,ko,ro,total)==(4,ks,rs,4096,4096+((ks+4095)//4096)*4096,size),"real U-Boot header/extent mismatch")
        rows.append({"role":role,"header_version":ver,"kernel_bytes":k,"ramdisk_bytes":r,
                     "kernel_file_offset":ko,"ramdisk_file_offset":ro,"header_reported_total_bytes":total,
                     "actual_fixed_fixture_bytes":size,"get_data_with_NULL_vendor_refused":True})
 print(json.dumps({"schema":"shioos.m22.uboot-header-host-harness.v1","upstream_commit":"e82ab63cb18f9abefde245ac9757e112749dcabf",
   "source_sha256":SOURCE_SHA,"header_sha256":HEADER_SHA,"actual_native_GCC_compile_exit":0,
   "unchanged_functions":{n:h(f.encode()) for n,f in zip(NAMES,functions)},
   "host_glue":"minimal types/compiler compatibility, ALIGN and pointer identity/no-op unmap; vendor parser stub aborts if reached; never reached; only header page used",
   "fixtures":rows,"vendor_boot_created_or_used":False,"full_uboot_built_or_run":False,
   "board_handoff_or_deployment_validated":False},indent=2))
if __name__=="__main__":main()
