/* SPDX-License-Identifier: MIT
 * Userspace test adapter only. Link to the two unmodified objects built for the
 * target kernel. No firmware, security routines, disk or USB access. */
typedef unsigned long size_t;
typedef unsigned char byte;
static long syscall3(long n,long a,long b,long c) {
 register long x0 __asm__("x0")=a, x1 __asm__("x1")=b, x2 __asm__("x2")=c, x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x8):"memory"); return x0;
}
static byte in[64UL<<20], scratch[8UL<<20]; static int busy,errored; static size_t output;
void *vmalloc_noprof(size_t n){ if(busy||n>sizeof(scratch))return 0;busy=1;return scratch; }
void vfree(void *p){ if(p==scratch && busy)busy=0;else errored=1; }
void *memcpy(void *out,const void *input,size_t n){byte*d=out;const byte*s=input;while(n--)*d++=*s++;return out;}
void *memmove(void *out,const void *input,size_t n){byte*d=out;const byte*s=input;if(d<=s)return memcpy(d,s,n);while(n){n--;d[n]=s[n];}return out;}
void *memset(void *out,int c,size_t n){byte*d=out;while(n--)*d++=(byte)c;return out;}
extern int unlz4(byte*,long,long(*)(void*,unsigned long),long(*)(void*,unsigned long),byte*,long*,void(*)(char*));
static void error(char *s){(void)s;errored=1;}
static long flush(void *src,size_t n){size_t i=0;if(n>(256UL<<20)-output)return -1;output+=n;
 while(i<n){long r=syscall3(64,1,(long)((byte*)src+i),n-i);if(r<=0)return -1;i+=r;}return n;}
static int run(void){size_t n=0,i=0;while(n<sizeof(in)){long r=syscall3(63,0,(long)(in+n),sizeof(in)-n);if(r<0)return 10;if(!r)break;n+=r;}
 if(!n||n==sizeof(in))return 11;
 while(i<n){while(i<n&&!in[i])i++;if(i==n)break;
 if(n-i<8||in[i]!=2||in[i+1]!=0x21||in[i+2]!=0x4c||in[i+3]!=0x18)return 12;
 long consumed=0; if(unlz4(in+i,n-i,0,flush,0,&consumed,error)||errored||busy||consumed<=0||(size_t)consumed>n-i)return 13;i+=consumed;}
 return output?0:14;}
__attribute__((noreturn)) void _start(void){syscall3(93,run(),0,0);__builtin_unreachable();}
