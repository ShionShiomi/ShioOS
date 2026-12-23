// SPDX-License-Identifier: MIT
// Read-only regular-file host adapter. No block device, GPT or hardware addresses.
#include "compat.h"
#include <fcntl.h>
#include <sys/stat.h>
#include <openssl/sha.h>
#include <libfdt.h>
#include <ylp_boot.h>
#include <ylp_armd.h>
static int fd,finished,transfers,short_at;
static void *bufs[3];
void sha256_csum_wd(const void *d,size_t n,u8 *h,size_t max_chunk){(void)max_chunk;assert(SHA256(d,n,h));}
lbaint_t blk_dread(struct blk_desc *b,lbaint_t s,lbaint_t n,void *dst){
    if(++transfers==short_at || !n || s>=16384 || n>16384-s) return 0;
    size_t bytes=n*b->blksz;
    return pread(fd,dst,bytes,s*b->blksz)==(ssize_t)bytes?n:0;
}
static int done(enum ylp_generation g,const u32 n[3],const char *cmd){
    if (g!=YLP_CURRENT || strcmp(cmd,"rdinit=/init ro loglevel=7") ||
        ylp_image(bufs[0],n[0]) || fdt_check_full(bufs[1],n[1]) || n[2]<10 ||
        memcmp(bufs[2],"\x1f\x8b",2)) return -EBADMSG;
    finished++;return 0;
}
static void decode(const char *s,u8 *out,int len){
    assert(strlen(s)==(size_t)len*2);
    for(int i=0;i<len;i++){unsigned c;assert(sscanf(s+2*i,"%2x",&c)==1);out[i]=c;}
}
int main(int argc,char **argv){
    if(argc!=12)return 2;
    struct stat st;fd=open(argv[1],O_RDONLY|O_NOFOLLOW);
    if(fd<0 || fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_size!=67108864) return 2;
    struct blk_desc b={4096,12};struct disk_partition part={0,16384,4096};
    struct ylp_load_plan p={.limit={YLP_MAX,YLP_DT_MAX,YLP_MAX},.finish=done};
    decode(argv[2],p.fs_uuid,16);
    for(int i=0;i<4;i++){
        p.target.bytes[i]=strtoul(argv[3+2*i],NULL,10);
        decode(argv[4+2*i],p.target.sha256[i],32);
        if(i<3){if(posix_memalign(&bufs[i],64,p.limit[i]))return 2;p.addr[i]=(ulong)bufs[i];}
    }
    short_at=atoi(argv[11]);
    int rc=ylp_read_volume(&b,&part,&p);
    printf("reader_rc=%d finish=%d block_reads=%d\n",rc,finished,transfers);
    for(int i=0;i<3;i++)free(bufs[i]);
    close(fd);return rc==0 && finished==1?0:1;
}
