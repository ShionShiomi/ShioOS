#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Distinct explicit host-selected split-ramdisk readback, fixed M23 fixtures only.

The two-argument public parser receives the selected RAMDISK header and vendor
companion. No U-Boot command/selector, board state or target operation is run.
"""
import argparse,importlib.util,json,re,subprocess,tempfile
from pathlib import Path
spec=importlib.util.spec_from_file_location("paired",Path(__file__).resolve().with_name("check_paired_parser.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
PRIOR_SHA="74e46ea961f14412db7c764e5cd4c162900d84b196615dd131c43dde5062e2a2"
SUFFIX=r'''
static unsigned char *readbuf(size_t n) {
 unsigned char *p=malloc(n);
 if(!p || fread(p,1,n,stdin)!=n) abort();
 return p;
}
static unsigned char *copy_pair(unsigned char *selected,size_t len,unsigned int expected_kernel,
 unsigned char *marker,unsigned char *dtb,unsigned char *generic) {
 struct andr_image_data data={0};
 unsigned char *out;
 ulong bo,vo;
 u32 btotal=0,vtotal=0;
 bootbuf=selected;bootlen=len; /* Explicit host selection; not board selector. */
 if(!is_android_boot_image_header(bootbuf) || !is_android_vendor_boot_image_header(vendorbuf))abort();
 if (((struct andr_boot_img_hdr_v3 *)bootbuf)->header_version!=4 ||
     ((struct andr_vnd_boot_img_hdr *)vendorbuf)->header_version!=4 ||
     ((struct andr_vnd_boot_img_hdr *)vendorbuf)->bootconfig_size!=0)abort();
 if(!android_image_get_bootimg_size(bootbuf,&btotal) || !android_image_get_vendor_bootimg_size(vendorbuf,&vtotal))abort();
 if(!android_image_get_data(bootbuf,vendorbuf,&data))abort();
 bo=map_to_sysmem(bootbuf);vo=map_to_sysmem(vendorbuf);
 if(data.header_version!=4 || data.kernel_size!=expected_kernel || data.kernel_ptr-bo!=4096 ||
    data.boot_ramdisk_size!=2048 || data.ramdisk_ptr-bo!=4096+ALIGN(expected_kernel,4096) ||
    data.vendor_ramdisk_ptr-vo!=4096 || data.vendor_ramdisk_size!=512 ||
    data.dtb_ptr-vo!=8192 || data.dtb_size!=118518 ||
    data.bootconfig_size!=0 || data.ramdisk_size!=2560 ||
    data.boot_img_total_size!=len || data.vendor_boot_img_total_size!=vendorlen ||
    btotal!=len || vtotal!=vendorlen)abort();
 if(memcmp(map_sysmem(data.vendor_ramdisk_ptr,512),marker,512) ||
    memcmp(map_sysmem(data.ramdisk_ptr,2048),generic,2048) ||
    memcmp(map_sysmem(data.dtb_ptr,118518),dtb,118518))abort();
 out=malloc(data.ramdisk_size);if(!out)abort();
 if(android_boot_append_bootconfig(&data,NULL,0,out)!=0 ||
    memcmp(out,marker,512) || memcmp(out+512,generic,2048))abort();
 printf("PAIR %u %u %u %u %lu\n",data.kernel_size,data.boot_ramdisk_size,
        data.vendor_ramdisk_size,data.ramdisk_size,data.ramdisk_ptr-bo);
 return out;
}
int main(void) {
 unsigned char *combined=readbuf(24354816), *split_ramdisk=readbuf(8192);
 unsigned char *marker,*dtb,*generic,*a,*b;
 vendorlen=131072;vendorbuf=readbuf(vendorlen);
 marker=readbuf(512);dtb=readbuf(118518);generic=readbuf(2048);
 if(fgetc(stdin)!=EOF)return 12;
 a=copy_pair(combined,24354816,24343040,marker,dtb,generic);
 /* Explicit independent ramdisk-header input, analogous to the public
    image-board selection result. No 3-file automatic parsing. */
 b=copy_pair(split_ramdisk,8192,0,marker,dtb,generic);
 if(memcmp(a,b,2560))return 13;
 puts("BOTH_ACTUAL_LOCAL_HEAP_COPIES_BYTE_IDENTICAL");
 free(a);free(b);free(combined);free(split_ramdisk);free(vendorbuf);
 free(marker);free(dtb);free(generic);return 0;
}
'''
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for n in ("source","header","vendor","marker","dtb","image","generic","combined","split-kernel","split-ramdisk","prior-report"):
    p.add_argument("--"+n,type=Path,required=True)
 a=p.parse_args()
 previous=json.loads(m.exact(a.prior_report,PRIOR_SHA))
 m.need(previous["pairs"][1]["role"]=="split-kernel" and previous["pairs"][1]["original_get_data_positive"] and
        previous["pairs"][1]["kernel_bytes"]==m.KS and previous["pairs"][1]["generic_ramdisk_bytes"]==0,"prior fixed kernel-only parser proof missing")
 src=m.exact(a.source,m.SOURCE_SHA).decode();hdr=m.exact(a.header,m.HEADER_SHA)
 vendor=m.exact(a.vendor,m.VENDOR_SHA,m.VLEN);marker=m.exact(a.marker,m.MARKER_SHA,m.VRS);dtb=m.exact(a.dtb,m.DTB_SHA,m.DTS)
 image=m.exact(a.image,m.IMAGE_SHA,m.KS);generic=m.exact(a.generic,m.GENERIC_SHA,m.RS);m.vendor_header(vendor,marker,dtb)
 fixtures={}
 for role in ("combined","split-kernel","split-ramdisk"):
    digest,size,_=m.FIXTURES[role];fixtures[role]=m.exact(getattr(a,role.replace("-","_")),digest,size)
 m.boot_header(fixtures["combined"],image,generic)
 m.boot_header(fixtures["split-kernel"],image,b"")
 m.boot_header(fixtures["split-ramdisk"],b"",generic)
 funcs=[m.named_function(src,n) for n in m.NAMES]
 with tempfile.TemporaryDirectory(prefix="m23-split-readback-") as tmp:
    t=Path(tmp);(t/"linux").mkdir()
    (t/"linux/types.h").write_text("#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64; typedef unsigned long ulong;\n")
    (t/"linux/compiler.h").write_text("/* Host compatibility only. */\n")
    (t/"android_image.h").write_bytes(hdr)
    c=t/"harness.c";c.write_text(m.PREFIX+"\n".join(funcs)+SUFFIX);exe=t/"harness"
    cc=subprocess.run(["gcc","-std=gnu11","-O2","-Wall","-Wextra","-Wno-pointer-sign","-I",str(t),str(c),"-o",str(exe)],capture_output=True,timeout=20)
    m.need(cc.returncode==0,"native selected-function compile failed")
    q=subprocess.run([exe],input=fixtures["combined"]+fixtures["split-ramdisk"]+vendor+marker+dtb+generic,
                    capture_output=True,timeout=10)
    m.need(q.returncode==0 and not q.stderr,"split readback harness failed")
    lines=q.stdout.decode("ascii").splitlines()
    m.need(lines==["PAIR 24343040 2048 512 2560 24350720","PAIR 0 2048 512 2560 4096","BOTH_ACTUAL_LOCAL_HEAP_COPIES_BYTE_IDENTICAL"],"unexpected actual readback")
 names=m.cpio_names(marker)+m.cpio_names(generic)
 m.need(names.count("init")==1,"unexpected init inventory")
 print(json.dumps({"schema":"shioos.m23.explicit-split-readback.v1",
  "upstream_commit":"e82ab63cb18f9abefde245ac9757e112749dcabf","actual_native_GCC_compile_exit":0,
  "actual_original_functions_sha256":{n:m.h(f.encode()) for n,f in zip(m.NAMES,funcs)},
  "previous_two_pair_evidence_sha256":PRIOR_SHA,
  "separate_kernel_fixture_exact_Image_sha256":m.IMAGE_SHA,
  "previous_separate_kernel_parser_report_kernel_bytes":m.KS,
  "distinct_host_selection_only":"select independent split-ramdisk fixture as first parser argument; no original board selector/command invoked",
  "combined_header_parser":{"kernel_bytes":m.KS,"generic_ramdisk_bytes":2048,"vendor_ramdisk_bytes":512,"copy_bytes":2560},
  "explicit_split_ramdisk_header_parser":{"kernel_bytes":0,"generic_ramdisk_bytes":2048,"vendor_ramdisk_bytes":512,"copy_bytes":2560},
  "both_actual_local_heap_copies_byte_identical":True,"both_exact_marker_then_generic":True,
  "actual_copy_digest_by_verified_equality":m.h(marker+generic),"copied_fragment_member_names":names,"init_entry_count":1,
  "three_files_not_automatically_consumed_by_two_argument_API":True,
  "independent_init_boot_path_on_actual_board_not_verified":True,"local_copy_not_exported":True,
  "full_uboot_built_or_run":False,"device_contact":False,"deployment_authorized":False},indent=2))
if __name__=="__main__":main()
