/* SPDX-License-Identifier: GPL-2.0-only
 * Local read-only checker, no composed FDT is ever written. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <libfdt.h>
#include "ylp_compose.h"
#include "board.inc"
#define LIMIT (2u << 20)
static unsigned char fw[LIMIT] __attribute__((aligned(8)));
static unsigned char result[LIMIT] __attribute__((aligned(8)));
static int read_fw(FILE *f) {
    size_t n = fread(fw,1,sizeof fw,f);
    if(ferror(f) || (n==sizeof fw && fgetc(f)!=EOF) || n<40) {
        puts("raw-fdt-unreadable-or-too-large"); return 2;
    }
    int rc=fdt_check_full(fw,n);
    printf("raw-fdt-check=%d\n",rc);
    if(rc) return 3;
    if(fdt_totalsize(fw)!=n) {puts("raw-fdt-size-mismatch");return 3;}
    rc=fdt_check_full(board,sizeof board);
    if(rc) {printf("public-board-check=%d\n",rc);return 4;}
    int root=fdt_path_offset(fw,"/rootparam"),len;
    const char *p=fdt_getprop(fw,root,"qcom,board_name",&len);
    printf("board-marker=%s\n",p && len==11 && !memcmp(p,"YLP_W00_VB",11)?"match":"different-or-missing");
    int reserved=fdt_path_offset(fw,"/reserved-memory"),ref=fdt_path_offset(board,"/reserved-memory");
    int mem=fdt_path_offset(fw,"/memory"),chosen=fdt_path_offset(fw,"/chosen");
    int lay=reserved>=0 && ref>=0 && mem>=0 && chosen>=0 &&
        fdt_address_cells(fw,0)==2 && fdt_size_cells(fw,0)==2 &&
        fdt_address_cells(fw,reserved)==2 && fdt_size_cells(fw,reserved)==2 &&
        ylp_same_property(fw,reserved,board,ref,"ranges");
    printf("layout=%s\n",lay?"match":"different-or-missing");
    if(lay) printf("splash-check=%d\n",ylp_splash_handoff(fw,mem,reserved,board,ref));
    rc=ylp_compose(fw,board,result,sizeof result);
    printf("compose-result=%d\n",rc);
    if(!rc) printf("composed-tree-structural-check=%d\n",fdt_check_full(result,fdt_totalsize(result)));
    return rc?5:0;
}
int main(int argc,char **argv) {
#ifdef HOST_TEST
    if(argc!=2) return 1;
    FILE *f=fopen(argv[1],"rb");
#else
    if(argc!=1) return 1;
    FILE *f=fopen("/sys/firmware/fdt","rb");
#endif
    if(!f) {puts("raw-fdt-open-failed");return 2;}
    int rc=read_fw(f);fclose(f);return rc;
}
