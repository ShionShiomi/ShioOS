/* Ordinary ARM64 user-mode smoke test. This is not Denial or VM evidence. */
#define _GNU_SOURCE 1
#include "embedder.h"
#include <assert.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(FAKE_ENGINE)
/* A specific native test fixture, with the same ABI but no desktop. */
static FlutterEngineResult fake_post(FlutterEngine e, VoidCallback cb, void *p) {
    assert(e != NULL);
    cb(p);                                 /* also test synchronous delivery */
    return kSuccess;
}
static FlutterEngineResult fake_run(size_t version, const FlutterRendererConfig *r,
    const FlutterProjectArgs *a, void *u, FlutterEngine *output) {
    assert(version==FLUTTER_ENGINE_VERSION && r->type==kOpenGL);
    assert(a->compositor->user_data==u && a->shutdown_dart_vm_when_done);
    typedef void(*draw_fn)(unsigned,int,int);
    draw_fn draw=(draw_fn)r->open_gl.gl_proc_resolver(u,"glDrawArrays");
    assert(draw != NULL && r->open_gl.make_current(u));
    FlutterBackingStoreConfig b={.struct_size=sizeof b};
    FlutterBackingStore store={.struct_size=sizeof store};
    assert(a->compositor->create_backing_store_callback(&b,&store,u));
    FlutterDamage out={.struct_size=sizeof out};
    r->open_gl.populate_existing_damage(u,7,&out);
    assert(out.num_rects == 1 && out.damage != NULL);
    draw(4,0,3);
    if (getenv("SHIO_M10")) {
        typedef void(*indexed_fn)(unsigned,int,unsigned,const void*);
        indexed_fn indexed=(indexed_fn)r->open_gl.gl_proc_resolver(u,"glDrawElements");
        assert(indexed);
        indexed(4,30,0x1403,(const void*)(uintptr_t)6);
    }
    FlutterPresentViewInfo view={.struct_size=sizeof view,.user_data=u,.layers_count=1};
    assert(a->compositor->present_view_callback(&view));
    FlutterPresentInfo info={.struct_size=sizeof info,.fbo_id=7};
    assert(r->open_gl.present_with_info(u,&info));
    assert(r->open_gl.clear_current(u));
    *output=(FlutterEngine)(uintptr_t)4;
    return kSuccess;
}
FlutterEngineResult FlutterEngineGetProcAddresses(FlutterEngineProcTable *p) {
    /* This feature test intentionally participates only in its compiled ABI. */
    if (!p || p->struct_size!=sizeof *p) return kInvalidArguments;
    p->Run=fake_run;
    p->PostRenderThreadTask=fake_post;
    return kSuccess;
}
#else
static int bit;
static bool current(void *d) { return *(int*)d == 2; }
static bool create(const FlutterBackingStoreConfig *c, FlutterBackingStore *b, void *d) {
    return c && b && current(d);
}
static bool present_view(const FlutterPresentViewInfo *i) { return i && current(i->user_data); }
static bool present_gl(void *d, const FlutterPresentInfo *i) { return current(d) && i->fbo_id==7; }
static void damage(void *d, intptr_t f, FlutterDamage *result) {
    static FlutterRect area={0,0,1,1};
    assert(current(d) && f==7);
    result->num_rects=1;
    result->damage=&area;
}
static void draw(unsigned mode,int first,int count) {
    assert(mode==4 && first==0 && count==3);
    bit |= 1;
}
static void indexed(unsigned mode,int count,unsigned type,const void *p) {
    assert(mode==4 && count==30 && type==0x1403 && (uintptr_t)p==6);
    bit |= 4;
}
static const unsigned char *meta_string(unsigned p) {
    if (p==0x1f01) return (const unsigned char*)"llvmpipe synthetic";
    if (p==0x1f02) return (const unsigned char*)"OpenGL ES 3.2 Mesa 26.3.1";
    return NULL;
}
static void meta_integer(unsigned p,int *x) {
    if (p==0x0ba2) { x[0]=x[1]=0; x[2]=1280; x[3]=800; return; }
    *x=p==0x85b5?0:3;
}
static unsigned char meta_enabled(unsigned p) { return p!=0x0c11; }
static void *resolve(void *d,const char *name) {
    if (!current(d)) return NULL;
    if (!strcmp(name,"glDrawArrays")) return (void*)draw;
    if (!strcmp(name,"glDrawElements")) return (void*)indexed;
    if (!strcmp(name,"glGetString")) return (void*)meta_string;
    if (!strcmp(name,"glGetIntegerv")) return (void*)meta_integer;
    if (!strcmp(name,"glIsEnabled")) return (void*)meta_enabled;
    return NULL;
}
static void task(void *d) { assert(current(d)); bit|=2; }
int main(int argc,char **argv) {
    assert(argc==2);
    void *h=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);
    assert(h);
    FlutterEngineResult (*get)(FlutterEngineProcTable *)=dlsym(h,"FlutterEngineGetProcAddresses");
    assert(get);
    FlutterEngineProcTable t={.struct_size=sizeof t};
    assert(get(&t)==kSuccess);
    int data=2;
    FlutterCompositor c={.struct_size=sizeof c,.user_data=&data,
        .create_backing_store_callback=create,.present_view_callback=present_view};
    FlutterProjectArgs a={.struct_size=sizeof a,.compositor=&c,.shutdown_dart_vm_when_done=true};
    FlutterRendererConfig r={.type=kOpenGL};
    r.open_gl=(FlutterOpenGLRendererConfig){.struct_size=sizeof r.open_gl,.make_current=current,
        .clear_current=current,.present_with_info=present_gl,.gl_proc_resolver=resolve,
        .populate_existing_damage=damage};
    FlutterEngine e=NULL;
    assert(t.Run(FLUTTER_ENGINE_VERSION,&r,&a,&data,&e)==kSuccess && e);
    assert(t.PostRenderThreadTask(e,task,&data)==kSuccess);
    assert(bit==(getenv("SHIO_M10")?7:3));
    dlclose(h);
    return 0;
}
#endif
