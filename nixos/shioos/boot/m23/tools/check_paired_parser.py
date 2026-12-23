#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only host checks for fixed M23 public Android-v4 format fixtures.

The original selected public U-Boot functions are compiled only in a temporary
native C harness. No vendor matching, device action, boot command or target code.
"""
import argparse,hashlib,json,re,stat,struct,subprocess,tempfile
from pathlib import Path
SOURCE_SHA="b3b92128b02941e6d83eb4fdd5d566cfa0be2f2998954f571351d42f6da09b6c"
HEADER_SHA="7d393506f964958b27463013e8ef74d1e856a3834cf52d56f2c4b4e105340bfb"
VENDOR_SHA="f1a74913be59b00c7ab0963978f5a1d3a81c77906211c1fc7e399694199d720b"
MARKER_SHA="b6bf4ae0ee8df022035c417009a9352ccd5cf979d1578edf0ad8e415bbee72a1"
DTB_SHA="2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138"
IMAGE_SHA="908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc"
GENERIC_SHA="9abe0a61055e7619a8fa267adb1cba5379ab53f2e6b78d462f43cebbbaa8df87"
FIXTURES={
 "combined":("d5367d977c0a79940ff71991c4609831927cb2baf8e4bd18922ddace5e23d326",24354816,2048),
 "split-kernel":("5f6ad8bfb0de6ea1fec067418ead1c849030ad8cbedb48c9461f845ecdc6e8ca",24350720,0),
 "split-ramdisk":("05a52f2319bc29eeb814aafa74f7527757984802559cb4b145e4980fa5635810",8192,2048)}
PAGE=4096; VLEN=131072; VRS=512; DTS=118518; KS=24343040; RS=2048
NAMES=("android_boot_image_v3_v4_parse_hdr","android_vendor_boot_image_v3_v4_parse_hdr",
 "android_boot_image_v0_v1_v2_parse_hdr","android_image_get_bootimg_size","android_image_get_vendor_bootimg_size",
 "android_image_get_data","is_android_vendor_boot_image_header","is_android_boot_image_header",
 "android_boot_append_bootconfig")
class Reject(ValueError):pass
def need(ok,why):
 if not ok:raise Reject(why)
def h(b):return hashlib.sha256(b).hexdigest()
def exact(p,sha,size=None):
 st=p.lstat();need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=64*1024*1024,"expected bounded plain input")
 b=p.read_bytes();need(h(b)==sha and (size is None or len(b)==size),"fixed input digest/size differs");return b
def align(n,a=PAGE):return (n+a-1)//a*a
def zero(b):return not any(b)
def vendor_header(v,marker,dtb):
 need(len(v)==VLEN and v[:8]==b"VNDRBOOT","not exact v4 vendor fixture framing")
 ver,page,_,_,ramdisk=struct.unpack_from("<5I",v,8)
 hs,ds=struct.unpack_from("<2I",v,2096)
 ts,count,es,bootconfig=struct.unpack_from("<4I",v,2112)
 need((ver,page,ramdisk,hs,ds,ts,count,es,bootconfig)==(4,PAGE,VRS,2128,DTS,108,1,108,0),"vendor header shape differs")
 need(zero(v[16:24]) and zero(v[28:2096]) and zero(v[2104:2112]),"unexpected nonzero placeholder/cmdline/name")
 ro=PAGE;do=ro+align(ramdisk);to=do+align(ds);end=to+align(ts)
 need(end==len(v) and zero(v[hs:PAGE]),"vendor extent/header padding differs")
 need(v[ro:ro+ramdisk]==marker and v[do:do+ds]==dtb,"actual marker or DTB payload differs")
 need(zero(v[ro+ramdisk:do]) and zero(v[do+ds:to]) and zero(v[to+ts:end]),"nonzero vendor padding")
 entry=v[to:to+ts];size,off,typ=struct.unpack_from("<3I",entry)
 need((size,off,typ)==(VRS,0,1) and entry[12:44]==b"shio-specimen".ljust(32,b"\0") and zero(entry[44:]),
      "unexpected fixed marker table shape")
 return {"header_version":ver,"page_size":page,"header_bytes":hs,
   "vendor_fragment_file_offset":ro,"vendor_fragment_bytes":ramdisk,
   "dtb_file_offset":do,"dtb_bytes":ds,"dtb_sha256":h(v[do:do+ds]),
   "table_file_offset":to,"table_bytes":ts,"bootconfig_size":bootconfig,"exact_total_bytes":end,"padding_all_zero":True}
def boot_header(b,expected_kernel,expected_ramdisk):
 need(b[:8]==b"ANDROID!" and len(b)>=PAGE,"not ordinary boot fixture")
 k,r,osv,hs,*rest=struct.unpack_from("<9I",b,8)
 need((k,r,osv,hs,rest)==(len(expected_kernel),len(expected_ramdisk),0,1584,[0,0,0,0,4]),"boot-v4 header differs")
 need(zero(b[44:PAGE]),"nonempty cmdline/signature/header padding")
 ro=PAGE+align(k);end=ro+align(r)
 need(end==len(b) and b[PAGE:PAGE+k]==expected_kernel and b[ro:ro+r]==expected_ramdisk and
      zero(b[PAGE+k:ro]) and zero(b[ro+r:end]),"boot payload or padding differs")
 return ro
def cpio_names(b):
 # Read existing uncompressed newc framing only; never extract any entry.
 pos=0;names=[]
 while pos+110<=len(b):
    header=b[pos:pos+110];need(header[:6]==b"070701","unexpected newc header")
    fields=[int(header[6+i*8:14+i*8],16) for i in range(13)]
    n=fields[11];size=fields[6];p=pos+110
    need(1<=n<=200 and p+n<=len(b) and b[p+n-1:p+n]==b"\0","bad newc name extent")
    name=b[p:p+n-1].decode("ascii");data=align(p+n,4);end=align(data+size,4)
    need(data+size<=len(b) and end<=len(b),"bad newc member extent")
    need(zero(b[p+n:data]) and zero(b[data+size:end]),"bad newc member padding")
    if name=="TRAILER!!!":
        need(size==0 and zero(b[end:]),"bad newc trailer/padding")
        return names
    need(name and name not in names and not name.startswith("/") and ".." not in name.split("/"),"bad newc path")
    names.append(name);pos=end
 raise Reject("newc trailer absent")
def named_function(src,name):
 start=re.search(r"^(?:static )?(?:void|bool|long) "+name+r"\(",src,re.M)
 need(start is not None,"public selected function missing")
 end=re.search(r"^\}$",src[start.start():],re.M);need(end is not None,"function end missing")
 return src[start.start():start.start()+end.end()]+"\n"

PREFIX=r'''/* Ordinary host glue only; selected functions below are unmodified from GPL-2.0+ U-Boot. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include "android_image.h"
#define ALIGN(x,a) (((x)+(a)-1)&~((a)-1))
static unsigned char *bootbuf, *vendorbuf;
static size_t bootlen, vendorlen;
static bool inregion(uintptr_t p,size_t n,unsigned char *base,size_t len)
{
 uintptr_t low=(uintptr_t)base;
 return p>=low && p-low<=len && n<=len-(p-low);
}
static ulong map_to_sysmem(const void *p)
{
 if (!inregion((uintptr_t)p,0,bootbuf,bootlen) && !inregion((uintptr_t)p,0,vendorbuf,vendorlen)) abort();
 return (ulong)(uintptr_t)p;
}
static void *map_sysmem(ulong p,unsigned long n)
{
 if (!inregion((uintptr_t)p,n,bootbuf,bootlen) && !inregion((uintptr_t)p,n,vendorbuf,vendorlen)) abort();
 return (void *)(uintptr_t)p;
}
static void unmap_sysmem(const void *p) { (void)map_to_sysmem(p); }
bool is_android_boot_image_header(const void *);
bool is_android_vendor_boot_image_header(const void *);
/* Absent bootconfig: these write helpers must never be called. */
static ulong add_trailer(ulong addr,ulong len) { (void)addr;(void)len;abort(); }
static long add_bootconfig_parameters(char *p,long n,ulong a,u32 s)
{ (void)p;(void)n;(void)a;(void)s;abort(); }
'''
SUFFIX=r'''
int main(int argc,char **argv) {
 struct andr_image_data d={0}, neg={0};
 u32 btotal=0,vtotal=0;
 size_t generic;
 unsigned char marker[512], dtb[118518], gen[2048], *copy;
 ulong bo,vo;
 if(argc!=2)return 10;
 if (!strcmp(argv[1],"combined")) {bootlen=24354816;generic=2048;}
 else if (!strcmp(argv[1],"split-kernel")) {bootlen=24350720;generic=0;}
 else return 11;
 vendorlen=131072;
 bootbuf=malloc(bootlen);vendorbuf=malloc(vendorlen);
 if (!bootbuf || !vendorbuf)return 12;
 if (fread(bootbuf,1,bootlen,stdin)!=bootlen || fread(vendorbuf,1,vendorlen,stdin)!=vendorlen
  || fread(marker,1,sizeof(marker),stdin)!=sizeof(marker) || fread(dtb,1,sizeof(dtb),stdin)!=sizeof(dtb)
  || fread(gen,1,generic,stdin)!=generic || fgetc(stdin)!=EOF)return 13;
 if (!is_android_boot_image_header(bootbuf) || !is_android_vendor_boot_image_header(vendorbuf))return 14;
 if (((struct andr_boot_img_hdr_v3 *)bootbuf)->header_version!=4 ||
     ((struct andr_vnd_boot_img_hdr *)vendorbuf)->header_version!=4 ||
     ((struct andr_vnd_boot_img_hdr *)vendorbuf)->bootconfig_size!=0)return 15;
 if (!android_image_get_bootimg_size(bootbuf,&btotal) || !android_image_get_vendor_bootimg_size(vendorbuf,&vtotal))return 16;
 if (!android_image_get_data(bootbuf,vendorbuf,&d))return 17;
 bo=map_to_sysmem(bootbuf);vo=map_to_sysmem(vendorbuf);
 if (d.header_version!=4 || d.kernel_size!=24343040 || d.kernel_ptr-bo!=4096 ||
     d.boot_ramdisk_size!=generic || d.ramdisk_ptr-bo!=24350720 ||
     d.vendor_ramdisk_size!=512 || d.vendor_ramdisk_ptr-vo!=4096 ||
     d.dtb_size!=118518 || d.dtb_ptr-vo!=8192 || d.bootconfig_size!=0 ||
     d.ramdisk_size!=512+generic || d.boot_img_total_size!=bootlen ||
     d.vendor_boot_img_total_size!=vendorlen || btotal!=bootlen || vtotal!=vendorlen)return 18;
 if (memcmp(map_sysmem(d.vendor_ramdisk_ptr,d.vendor_ramdisk_size),marker,512) ||
     memcmp(map_sysmem(d.dtb_ptr,d.dtb_size),dtb,118518) ||
     (generic && memcmp(map_sysmem(d.ramdisk_ptr,d.boot_ramdisk_size),gen,generic)))return 19;
 /* Local heap buffer only, not a boot placement/address. Verify unchanged
    upstream copy puts vendor then generic without page padding. */
 copy=malloc(d.ramdisk_size);
 if (!copy)return 20;
 if (android_boot_append_bootconfig(&d,NULL,0,copy)!=0 ||
     memcmp(copy,marker,512) || (generic && memcmp(copy+512,gen,generic)))return 21;
 free(copy);
 printf("POSITIVE %u %u %u %u %lu %lu %lu %u %u\n",
 d.kernel_size,d.boot_ramdisk_size,d.vendor_ramdisk_size,d.ramdisk_size,
 d.ramdisk_ptr-bo,d.vendor_ramdisk_ptr-vo,d.dtb_ptr-vo,btotal,vtotal);
 if (android_image_get_data(bootbuf,NULL,&neg))return 22;
 vendorbuf[0]^=1;
 memset(&neg,0,sizeof(neg));
 if (android_image_get_data(bootbuf,vendorbuf,&neg))return 23;
 vendorbuf[0]^=1;
 /* Safe inbounds payload-only change, no malformed lengths. Generic header
    parser does not authenticate payload; exact marker comparison detects it. */
 vendorbuf[4096]^=1;memset(&neg,0,sizeof(neg));
 if (!android_image_get_data(bootbuf,vendorbuf,&neg) ||
     !memcmp(map_sysmem(neg.vendor_ramdisk_ptr,512),marker,512))return 24;
 vendorbuf[4096]^=1;
 printf("PAYLOAD_CORRUPTION_HEADER_PARSER_ACCEPTED_BYTE_CHECK_REJECTED\n");
 free(bootbuf);free(vendorbuf);return 0;
}
'''

def main():
 p=argparse.ArgumentParser(description=__doc__)
 for n in ("source","header","vendor","marker","dtb","image","generic","combined","split-kernel","split-ramdisk"):
    p.add_argument("--"+n,type=Path,required=True)
 a=p.parse_args()
 src=exact(a.source,SOURCE_SHA).decode();hdr=exact(a.header,HEADER_SHA)
 vendor=exact(a.vendor,VENDOR_SHA,VLEN);marker=exact(a.marker,MARKER_SHA,VRS);dtb=exact(a.dtb,DTB_SHA,DTS)
 image=exact(a.image,IMAGE_SHA,KS);generic=exact(a.generic,GENERIC_SHA,RS)
 vh=vendor_header(vendor,marker,dtb)
 marker_names=cpio_names(marker);generic_names=cpio_names(generic)
 need("init" not in marker_names and generic_names.count("init")==1,"marker/generic init distinction lost")
 # Independent exact bytes check also rejects the bounded marker mutation.
 bad=bytearray(vendor);bad[PAGE]^=1
 try:vendor_header(bad,marker,dtb)
 except Reject:pass
 else:raise Reject("payload mutation passed strict byte validation")
 funcs=[named_function(src,n) for n in NAMES]
 rows=[]
 with tempfile.TemporaryDirectory(prefix="m23-uboot-host-") as tmp:
    t=Path(tmp);(t/"linux").mkdir();(t/"linux/types.h").write_text("#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64; typedef unsigned long ulong;\n")
    (t/"linux/compiler.h").write_text("/* Host compatibility only. */\n")
    (t/"android_image.h").write_bytes(hdr);c=t/"harness.c";c.write_text(PREFIX+"\n".join(funcs)+SUFFIX)
    exe=t/"harness";cc=subprocess.run(["gcc","-std=gnu11","-O2","-Wall","-Wextra","-Wno-pointer-sign","-I",str(t),str(c),"-o",str(exe)],capture_output=True,timeout=20)
    need(cc.returncode==0,"native selected-function C harness compile failed")
    for role in ("combined","split-kernel"):
        digest,sz,gsize=FIXTURES[role];boot=exact(getattr(a,role.replace("-","_")),digest,sz);g=generic if gsize else b""
        ro=boot_header(boot,image,g)
        q=subprocess.run([exe,role],input=boot+vendor+marker+dtb+g,capture_output=True,timeout=10)
        need(q.returncode==0 and not q.stderr,"native genuine positive-parser harness failed")
        lines=q.stdout.decode("ascii").splitlines()
        need(len(lines)==4 and lines[1:]==["For boot header v3+ vendor boot image has to be provided","Incorrect vendor boot image header","PAYLOAD_CORRUPTION_HEADER_PARSER_ACCEPTED_BYTE_CHECK_REJECTED"],"unexpected positive/negative parser behavior")
        found=re.fullmatch(r"POSITIVE (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)",lines[0])
        need(found is not None and tuple(map(int,found.groups()))==(KS,gsize,VRS,VRS+gsize,ro,PAGE,2*PAGE,sz,VLEN),"unexpected C parser ranges")
        rows.append({"role":role,"original_get_data_positive":True,"kernel_bytes":KS,"generic_ramdisk_bytes":gsize,
            "vendor_ramdisk_bytes":VRS,"combined_ramdisk_declared_bytes":VRS+gsize,
            "generic_ramdisk_file_offset":ro,"vendor_ramdisk_file_offset":PAGE,"public_dtb_file_offset":2*PAGE,
            "public_dtb_bytes":DTS,"public_dtb_bytes_equal_reference":True,"public_dtb_sha256":h(dtb),
            "boot_size_query_bytes":sz,"vendor_size_query_bytes":VLEN,"local_heap_copy_equal_vendor_then_generic":True,
            "local_heap_copy_expected_sha256":h(marker+g),"local_heap_copy_bytes":len(marker+g),
            "newc_member_names_in_copied_fragments":marker_names+(generic_names if gsize else []),
            "init_entry_count_in_copied_fragments":generic_names.count("init") if gsize else 0,
            "missing_vendor_refused":True,"wrong_vendor_magic_refused":True,
            "payload_only_corruption_accepted_by_header_parser_but_rejected_by_exact_payload_check":True})
 # This third fixture is validated independently; never passed to the 2-argument
 # parser above. Explicitly no merge of separate init_boot claimed.
 sd,ss,_=FIXTURES["split-ramdisk"];s=exact(a.split_ramdisk,sd,ss);boot_header(s,b"",generic)
 print(json.dumps({"schema":"shioos.m23.uboot-paired-host-harness.v1",
   "upstream_commit":"e82ab63cb18f9abefde245ac9757e112749dcabf","source_sha256":SOURCE_SHA,"header_sha256":HEADER_SHA,
   "actual_native_GCC_compile_exit":0,"unchanged_functions":{n:h(f.encode()) for n,f in zip(NAMES,funcs)},
   "host_glue":"bounded host pointer mapping and minimal types/ALIGN; no-op checked unmap; two bootconfig write helpers abort if called and were never called because bootconfig absent",
   "vendor_fixture_sha256":VENDOR_SHA,"vendor_header_readonly_validation":vh,
   "marker_newc_names":marker_names,"generic_newc_names":generic_names,
   "pairs":rows,"separate_split_ramdisk_fixture_exact_readonly_check":True,
   "split_ramdisk_not_passed_to_2_argument_api":True,"split_ramdisk_merged":False,
   "full_uboot_built_or_run":False,"device_contact":False,"matched_vendor_or_board_handoff_verified":False,
   "local_copy_not_exported":True,"deployment_authorized":False},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
