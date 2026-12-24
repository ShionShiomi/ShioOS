/* SPDX-License-Identifier: MIT
 * System-start wrapper for the published YLP U-Boot EL1 port.
 * Physical RAM writes require runtime FDT checks; upstream U-Boot
 * verifies the real GPT and reads the selected recovery_a ext4 volume.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef unsigned long uptr;
#define BASE 0xc7800000ULL
#define END (BASE+0x200000ULL)
#define FMIN 0xc7a00000ULL
#define FMAX 0xd5ce8000ULL
#define FB 0xfc800000ULL
#define FB_BYTES 0x2b00000ULL
#define STRIDE 12800ULL
#define FDT_MAGIC 0xd00dfeedU
extern const u8 mod_start[],mod_end[],control_start[],control_end[],selection_start[],selection_end[];
static u32 be32(const u8*p){return ((u32)p[0]<<24)|((u32)p[1]<<16)|((u32)p[2]<<8)|p[3];}
static u64 be64(const u8*p){return ((u64)be32(p)<<32)|be32(p+4);}
static int eq(const char*a,const char*b){while(*a&&*a==*b){a++;b++;}return *a==*b;}
static int strval(const u8*p,u32 n,const char*s){u32 i=0;for(;i<n&&s[i];i++)if(p[i]!=(u8)s[i])return 0;return i+1==n&&!p[i]&&!s[i];}
static int zlen(const u8*p,const u8*end,u32*n){*n=0;while(p<end){if(!*p)return 1;p++;(*n)++;}return 0;}
static int interval(u64 a,u64 n,u64 lo,u64 hi){return n&&a>=lo&&a<hi&&n<=hi-a;}
static int intersects(u64 a,u64 n,u64 b,u64 m){if(!n||!m)return 0;if(a+n<a||b+m<b)return 1;return a<b+m&&b<a+n;}
static int nonoverlap(u64 a,u64 n,u64 b,u64 m){return !intersects(a,n,b,m);}
enum node {OTHER,ROOT,PARAM,MEM,RESERVED,SPLASH,RES_CHILD,CHOSEN};
struct result {u32 screen;u32 relocate;u32 memorybanks;u32 childcount;};
static struct result inspect(const u8*f,u32 max,u64 fp,u64 source,u64 source_n){
    struct result r={0,0,0,0};
    u32 total,st,ss,sn,tn,ro,version,depth=0,seenend=0;
    u32 board=0,splashreg=0,label=0,splash_nomap=0,root_ac=0,root_sc=0,res_ac=0,res_sc=0,mem_seen=0,res_seen=0,splash_seen=0,chosen_seen=0;
    u32 fb_bank=0,dst_bank=0,dst_clear=1,fb_clear=1,irs=0,ire=0;
    u64 init_s=0,init_e=0;
    enum node stack[32];
    const u8 *p,*end,*strings;
    if(max<40||be32(f)!=FDT_MAGIC)return r;
    total=be32(f+4);st=be32(f+8);ss=be32(f+12);ro=be32(f+16);version=be32(f+20);sn=be32(f+32);tn=be32(f+36);
    if(version<17||total>max||total<40||st<40||ss<40||ro<40||st>total||ss>total||ro>total||tn>total-st||sn>total-ss||st%4||ro%8||intersects(st,tn,ss,sn))return r;
    if(!nonoverlap(BASE,END-BASE,fp,total)||!nonoverlap(BASE,END-BASE,source,source_n))dst_clear=0;
    if(!nonoverlap(FB,FB_BYTES,fp,total)||!nonoverlap(FB,FB_BYTES,source,source_n))fb_clear=0;
    /* Memory reserve map must be terminated and must not overlap the destination. */
    u32 j=ro;
    for(;;){
        if(j>total||16>total-j||intersects(j,16,st,tn)||intersects(j,16,ss,sn))return r;
        u64 a=be64(f+j),n=be64(f+j+8);j+=16;
        if(!a&&!n)break;
        if(a+n<a)return r;
        if(!nonoverlap(BASE,END-BASE,a,n))dst_clear=0;
        if(!nonoverlap(FB,FB_BYTES,a,n))fb_clear=0;
    }
    p=f+st;end=p+tn;strings=f+ss;
    while(p+4<=end){
        u32 t=be32(p);p+=4;
        if(t==1){
            u32 len;enum node k=OTHER;const char*name=(const char*)p;
            if(depth>=32||!zlen(p,end,&len)||((len+1+3)&~3U)>(u32)(end-p))return r;
            if(depth==0){if(len)return r;k=ROOT;}
            else if(depth==1&&stack[0]==ROOT){
                if(eq(name,"rootparam"))k=PARAM;
                else if(eq(name,"memory")){if(mem_seen++)return r;k=MEM;}
                else if(eq(name,"reserved-memory")){if(res_seen++)return r;k=RESERVED;}
                else if(eq(name,"chosen")){if(chosen_seen++)return r;k=CHOSEN;}
            }else if(depth==2&&stack[1]==RESERVED){r.childcount++;k=RES_CHILD;if(eq(name,"splash_region")){if(splash_seen++)return r;k=SPLASH;}}
            stack[depth++]=k;p+=(len+1+3)&~3U;
        }else if(t==2){if(!depth)return r;depth--;}
        else if(t==3){
            if(!depth||p+8>end)return r;
            u32 n=be32(p),off=be32(p+4),dummy;p+=8;
            if(off>=sn||!zlen(strings+off,strings+sn,&dummy)||n>(u32)(end-p)||((n+3)&~3U)>(u32)(end-p))return r;
            const char*name=(const char*)strings+off;enum node k=stack[depth-1];
            if(k==ROOT&&eq(name,"#address-cells")){if(n!=4||be32(p)!=2||root_ac++)return r;}
            else if(k==ROOT&&eq(name,"#size-cells")){if(n!=4||be32(p)!=2||root_sc++)return r;}
            else if(k==RESERVED&&eq(name,"#address-cells")){if(n!=4||be32(p)!=2||res_ac++)return r;}
            else if(k==RESERVED&&eq(name,"#size-cells")){if(n!=4||be32(p)!=2||res_sc++)return r;}
            else if(k==PARAM&&eq(name,"qcom,board_name")){if(board++||!strval(p,n,"YLP_W00_VB"))return r;}
            else if(k==MEM&&eq(name,"reg")){
                if(r.memorybanks||!n||n%16)return r;
                r.memorybanks=n/16;
                for(u32 i=0;i<n;i+=16){u64 a=be64(p+i),s=be64(p+i+8);if(s+a<a)return r;if(interval(FB,FB_BYTES,a,a+s))fb_bank++;else if(intersects(FB,FB_BYTES,a,s))fb_clear=0;if(interval(BASE,END-BASE,a,a+s))dst_bank++;else if(intersects(BASE,END-BASE,a,s))dst_clear=0;}
            }else if((k==RES_CHILD||k==SPLASH)&&eq(name,"reg")){
                if(n!=16)return r;
                u64 a=be64(p),s=be64(p+8);if(s+a<a)return r;
                if(k==SPLASH){if(splashreg++||a!=FB||s!=FB_BYTES)return r;}
                else if(!nonoverlap(FB,FB_BYTES,a,s))fb_clear=0;
                if(!nonoverlap(BASE,END-BASE,a,s))dst_clear=0;
            }else if(k==SPLASH&&eq(name,"label")){
                if(label++||!strval(p,n,"cont_splash_region"))return r;
            }else if(k==SPLASH&&eq(name,"no-map")){splash_nomap=1;}
            else if(k==CHOSEN&&eq(name,"linux,initrd-start")){if(irs++||(n!=4&&n!=8))return r;init_s=n==4?be32(p):be64(p);}
            else if(k==CHOSEN&&eq(name,"linux,initrd-end")){if(ire++||(n!=4&&n!=8))return r;init_e=n==4?be32(p):be64(p);}
            p+=(n+3)&~3U;
        }else if(t==4)continue;
        else if(t==9){if(depth)return r;seenend=1;break;}
        else return r;
    }
    if(!seenend||!root_ac||!root_sc||!res_ac||!res_sc||!board||!splashreg||!label||splash_nomap||fb_bank!=1||!fb_clear)return r;
    if(irs!=ire||(irs&&init_e<=init_s))return r;
    if(irs&&!nonoverlap(FB,FB_BYTES,init_s,init_e-init_s))return r;
    if(irs&&!nonoverlap(BASE,END-BASE,init_s,init_e-init_s))dst_clear=0;
    r.screen=1;
    r.relocate=(dst_bank==1&&dst_clear&&r.memorybanks==22&&r.childcount==68&&irs==1);
    return r;
}
#ifndef HOST_TEST
static void tile(u32 x,u32 y,u32 color){
    for(u32 j=0;j<40;j++){
        volatile u32*p=(volatile u32*)(uptr)(FB+(u64)(y+j)*STRIDE+(u64)x*4);
        for(u32 i=0;i<64;i++)p[i]=color;
    }
    __asm__ volatile("dsb sy":::"memory");
}
static void copy(volatile u8*d,const u8*s,u64 n){while(n--)*d++=*s++;}
uptr firstlight_main(const u8*f,u64 start,u64 end,u64 el){
    u64 fp=(u64)(uptr)f;
    if(end<=start||fp&7||fp<FMIN||fp>FMAX-40)return 0;
    u64 max=FMAX-fp;if(max>0x200000)max=0x200000;
    struct result r=inspect(f,(u32)max,fp,start,end-start);
    if(!r.screen)return 0;
    tile(32,32,0x00ff00); /* green: original live FDT and splash contract accepted */
    if(el!=1){tile(112,32,0x0080ff);return 0;} /* blue: EL2, no EL change */
    u64 mpidr;__asm__ volatile("mrs %0,mpidr_el1":"=r"(mpidr));
    if(!r.relocate||(mpidr&0xffffffULL)||((mpidr>>32)&0xffULL)){tile(112,32,0xff0000);return 0;}
    u64 mn=(u64)(mod_end-mod_start),cn=(u64)(control_end-control_start);
    if(mn>0xff000||cn>0x20000||(u64)(selection_end-selection_start)!=188){tile(112,32,0xff0000);return 0;}
    volatile u8*d=(volatile u8*)(uptr)BASE;
    /* Actual per-owner selection: verified pre-unlock GPT, exact volume manifest. */
    for(u64 i=0;i<END-BASE;i++)d[i]=0;
    copy(d+0x100,selection_start,188);
    copy(d+0x1000,mod_start,mn);
    copy(d+0x100000,control_start,cn);
    __asm__ volatile("dsb sy":::"memory");
    tile(112,32,0xffff00);
    return (uptr)(BASE+0x1000);
}
#else
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char**argv){
    if(argc!=5)return 2;
    FILE*f=fopen(argv[1],"rb");if(!f)return 2;u8 buf[2<<20];size_t n=fread(buf,1,sizeof(buf),f);fclose(f);
    struct result r=inspect(buf,n,strtoull(argv[2],0,0),strtoull(argv[3],0,0),strtoull(argv[4],0,0));
    printf("%u %u %u %u\n",r.screen,r.relocate,r.memorybanks,r.childcount);
    return 0;
}
#endif
