// SPDX-License-Identifier: MIT
/* Offline adapter; call the unchanged board resource consumer on regular files. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
#include <libfdt.h>
#include <ylp_resources.h>
static void *load(const char *name) {
    struct stat st; if(stat(name,&st)||!S_ISREG(st.st_mode)||st.st_size<40||st.st_size>16777216)return NULL;
    FILE *f=fopen(name,"rb");if(!f)return NULL;size_t n=(size_t)st.st_size;void *b=malloc(n);
    int ok=b && fread(b,1,n,f)==n && !fdt_check_full(b,n) && fdt_totalsize(b)==n; fclose(f);
    if(!ok){free(b);return NULL;}return b;
}
int main(int argc,char **argv) {
    if(argc!=3)return 2;void *s=load(argv[1]), *c=load(argv[2]);if(!s||!c)return 2;
    struct ylp_resources r={0};int rc=ylp_resolve_resources(s,c,&r);
    if(rc){fprintf(stderr,"upstream resolver rejected: %d\n",rc);return 1;}
    printf("resolved sid=%u mask=%u spi=%u xo_hz=%u ref_hz=%u ddr_kbps=%u cpu_kbps=%u\n",r.sid,r.mask,r.spi,r.xo_hz,r.ref_hz,r.ddr.peak_kbps,r.cpu.peak_kbps);
    return 0;
}
