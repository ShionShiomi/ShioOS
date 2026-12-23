/* Opt-in: Linux user-mode perf frames for the observer's OWN raster TID.
 * Normal kernel permissions and sysctls are not altered. No ptrace,
 * sampled stack memory, register dumps, raw PCs, names or paths emitted. */
#ifndef SHIO_M10_SELF_PERF_H
#define SHIO_M10_SELF_PERF_H
#include <errno.h>
#include <linux/perf_event.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>

enum { MOD_LLVM, MOD_GALLIUM, MOD_EGL, MOD_FLUTTER, MOD_DENIAL, MOD_LIBC, MOD_OTHER, MODS };
struct shio_perf {
    int fd, err;
    void *map;
    size_t size;
};
struct shio_exec_seg { unsigned long lo, hi; unsigned label; };
struct shio_perf_counts { unsigned samples, chains, pc[MODS], chain[MODS], malformed; };

static inline unsigned shio_label(const char *path) {
    if (!strncmp(path,"libLLVM.so.",11)) return MOD_LLVM;
    if (!strncmp(path,"libgallium-",11)) return MOD_GALLIUM;
    if (!strncmp(path,"libEGL_mesa.so.",15)) return MOD_EGL;
    if (!strcmp(path,"libflutter_engine.so")) return MOD_FLUTTER;
    if (!strcmp(path,"deniald")) return MOD_DENIAL;
    if (!strcmp(path,"libc.so.6")) return MOD_LIBC;
    return MOD_OTHER;
}

static inline unsigned shio_pc_module(uint64_t pc,const struct shio_exec_seg *s,size_t n) {
    for (size_t i=0;i<n;++i)
        if (pc>=s[i].lo && pc<s[i].hi) return s[i].label;
    return MOD_OTHER;
}

static inline struct shio_perf_counts shio_perf_read(const unsigned char *bytes,size_t n,
                                                    const struct shio_exec_seg *s,size_t ns) {
    struct shio_perf_counts r={0};
    size_t at=0;
    while (n-at >= sizeof(struct perf_event_header)) {
        struct perf_event_header h;
        memcpy(&h,bytes+at,sizeof h);
        if (h.size<sizeof h || h.size>n-at) { ++r.malformed; return r; }
        if (h.type==PERF_RECORD_SAMPLE) {
            const unsigned char *p=bytes+at+sizeof h;
            uint64_t ip,k;
            if (h.size<sizeof h+16) { ++r.malformed; return r; }
            memcpy(&ip,p,8); memcpy(&k,p+8,8);
            if (k>24 || h.size!=sizeof h+16+8*k) { ++r.malformed; return r; }
            r.samples++;
            r.pc[shio_pc_module(ip,s,ns)]++;
            unsigned seen=0;
            for (size_t j=0;j<k;++j) {
                uint64_t ci;
                memcpy(&ci,p+16+8*j,8);
                if (ci>=(uint64_t)PERF_CONTEXT_MAX || ci==ip) continue;
                seen |= 1u<<shio_pc_module(ci,s,ns);
            }
            if (seen) r.chains++;
            for (unsigned j=0;j<MODS;++j) if (seen&(1u<<j)) r.chain[j]++;
        } else ++r.malformed; /* count lost/unexpected records as incomplete */
        at+=h.size;
    }
    if (at!=n) ++r.malformed;
    return r;
}

static inline struct shio_perf shio_perf_open(void) {
    struct shio_perf p={.fd=-1,.err=0,.map=MAP_FAILED,.size=0};
    struct perf_event_attr attr={0};
    attr.type=PERF_TYPE_SOFTWARE; attr.size=sizeof attr;
    attr.config=PERF_COUNT_SW_TASK_CLOCK; attr.sample_period=25000000; /* 40 per CPU second */
    attr.sample_type=PERF_SAMPLE_IP|PERF_SAMPLE_CALLCHAIN;
    attr.disabled=1; attr.exclude_kernel=1; attr.exclude_hv=1;
    attr.exclude_callchain_kernel=1; attr.sample_max_stack=12;
    p.fd=(int)syscall(SYS_perf_event_open,&attr,0,-1,-1,PERF_FLAG_FD_CLOEXEC);
    if (p.fd<0) { p.err=errno; return p; }
    long page=sysconf(_SC_PAGESIZE);
    if (page<4096 || page>65536) { p.err=EINVAL; return p; }
    p.size=9*(size_t)page;         /* fixed metadata + eight data pages */
    p.map=mmap(NULL,p.size,PROT_READ|PROT_WRITE,MAP_SHARED,p.fd,0);
    if (p.map==MAP_FAILED) { p.err=errno; return p; }
    if (ioctl(p.fd,PERF_EVENT_IOC_ENABLE,0)!=0) p.err=errno;
    return p;
}

static inline void shio_perf_end(struct shio_perf p) {
    struct shio_perf_counts c={0};
    if (!p.err) {
        if (ioctl(p.fd,PERF_EVENT_IOC_DISABLE,0)!=0) p.err=errno;
        else {
            const struct perf_event_mmap_page *m=p.map;
            uint64_t end=__atomic_load_n(&m->data_head,__ATOMIC_ACQUIRE);
            if (m->data_offset>=p.size || m->data_size>p.size-m->data_offset || end>m->data_size)
                c.malformed=1;
            else {
                /* Captured same-process executable mappings only. Store a
                 * fixed set of library families in evidence, no address/path. */
                struct shio_exec_seg seg[256];
                size_t ns=0;
                char line[768];
                FILE *f=fopen("/proc/self/maps","re");
                if (f) {
                    for (unsigned ln=0; ln<4096 && ns<256 && fgets(line,sizeof line,f); ++ln) {
                        unsigned long lo,hi;
                        char perms[5];
                        if (sscanf(line,"%lx-%lx %4s",&lo,&hi,perms)!=3 || perms[2]!='x') continue;
                        char *pname=strrchr(line,'/');
                        if (!pname) continue;
                        ++pname;
                        pname[strcspn(pname,"\n")]=0;
                        unsigned label=shio_label(pname);
                        if (label!=MOD_OTHER) seg[ns++]=(struct shio_exec_seg){lo,hi,label};
                    }
                    fclose(f);
                }
                c=shio_perf_read((const unsigned char*)p.map+m->data_offset,end,seg,ns);
            }
        }
    }
    if (p.map!=MAP_FAILED) munmap(p.map,p.size);
    if (p.fd>=0) close(p.fd);
    char msg[400];
    int n=snprintf(msg,sizeof msg,
        "SHIO_M10_PROFILE errno=%d samples=%u chains=%u invalid=%u "
        "leaf=%u,%u,%u,%u,%u,%u,%u chain=%u,%u,%u,%u,%u,%u,%u\n",
        p.err,c.samples,c.chains,c.malformed,c.pc[0],c.pc[1],c.pc[2],c.pc[3],c.pc[4],c.pc[5],c.pc[6],
        c.chain[0],c.chain[1],c.chain[2],c.chain[3],c.chain[4],c.chain[5],c.chain[6]);
    if (n>0 && (size_t)n<sizeof msg) { ssize_t ignored=write(2,msg,(size_t)n); (void)ignored; }
}
#endif
