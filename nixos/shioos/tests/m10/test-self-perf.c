/* ABI parser contract only. It does not open perf or inspect any process. */
#define _GNU_SOURCE 1
#include "self-perf.h"
#include <assert.h>

int main(void) {
    const struct shio_exec_seg m[]={{10,20,MOD_LLVM},{20,30,MOD_GALLIUM}};
    struct rec {
        struct perf_event_header header;
        uint64_t ip,n,ips[3];
    } r={.header={PERF_RECORD_SAMPLE,0,sizeof(struct rec)},
         .ip=13,.n=3,.ips={(uint64_t)PERF_CONTEXT_USER,13,25}};
    struct shio_perf_counts x=shio_perf_read((const unsigned char*)&r,sizeof r,m,2);
    assert(x.samples==1 && x.chains==1 && x.pc[MOD_LLVM]==1 && x.chain[MOD_GALLIUM]==1 && !x.malformed);
    r.n=30;
    assert(shio_perf_read((const unsigned char*)&r,sizeof r,m,2).malformed==1);
    assert(shio_perf_read((const unsigned char*)&r,3,m,2).malformed==1);
    return 0;
}
