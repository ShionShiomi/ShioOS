/* SPDX-License-Identifier: MIT
 * Offline ARM64 syscall adapter for actual Kbuild composer+libfdt objects. */
typedef unsigned long size_t;typedef unsigned char u8;
static u8 input[2<<20] __attribute__((aligned(8))), board[2<<20] __attribute__((aligned(8))), output[2<<20] __attribute__((aligned(8)));
static long sc(long n,long a,long b,long c){
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c,x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x8):"memory");return x0;}
static void readall(void *p,size_t n){size_t i=0;while(i<n){long r=sc(63,0,(long)((u8*)p+i),n-i);if(r<=0)sc(93,10,0,0);i+=r;}}
void *memcpy(void*d,const void*s,size_t n){for(size_t i=0;i<n;i++)((u8*)d)[i]=((const u8*)s)[i];return d;}
void *memmove(void*d,const void*s,size_t n){if(d<=s)return memcpy(d,s,n);while(n){n--;((u8*)d)[n]=((const u8*)s)[n];}return d;}
void *memset(void*d,int c,size_t n){for(size_t i=0;i<n;i++)((u8*)d)[i]=(u8)c;return d;}
void *memchr(const void*s,int c,size_t n){for(size_t i=0;i<n;i++)if(((const u8*)s)[i]==(u8)c)return (u8*)s+i;return 0;}
int bcmp(const void*a,const void*b,size_t n){for(size_t i=0;i<n;i++)if(((const u8*)a)[i]!=((const u8*)b)[i])return 1;return 0;}
size_t strlen(const char*s){size_t n=0;while(s[n])n++;return n;}
size_t strnlen(const char*s,size_t max){size_t n=0;while(n<max&&s[n])n++;return n;}
int strncmp(const char*a,const char*b,size_t n){for(size_t i=0;i<n;i++){int x=(u8)a[i]-(u8)b[i];if(x||!a[i])return x;}return 0;}
int strcmp(const char*a,const char*b){while(*a&&*a==*b){a++;b++;}return (u8)*a-(u8)*b;}
char *strrchr(const char*s,int c){char *r=0;do {if(*s==(char)c)r=(char*)s;}while(*s++);return r;}
extern int shio_ylp_compose_checked(const void*,size_t,const void*,size_t,void*,size_t);
__attribute__((noreturn)) void _start(void){
 unsigned int sizes[2];readall(sizes,8);
 if(sizes[0]>sizeof(input)||sizes[1]>sizeof(board))sc(93,11,0,0);
 readall(input,sizes[0]);readall(board,sizes[1]);
 int result=shio_ylp_compose_checked(input,sizes[0],board,sizes[1],output,sizeof(output));
 if(sc(64,1,(long)&result,4)!=4)sc(93,12,0,0);
 sc(93,0,0,0);__builtin_unreachable();}
