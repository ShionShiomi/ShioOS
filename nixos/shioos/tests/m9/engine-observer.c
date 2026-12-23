/* ShioOS M9: opt-in observer for the pinned Flutter embedder ABI.
 * This DSO is only loaded by a disposable QEMU fixture. Its direct dependency
 * is the original vendor engine; it never changes the engine or its output.
 */
#define _GNU_SOURCE 1
#include "embedder.h"
#include "../m10/gl-observation.h"
#include "../m10/self-perf.h"
#include <dlfcn.h>
#include <inttypes.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define M9_LIMIT 2048
static _Atomic uint64_t sequence = 1;
static _Atomic int damage_tid;
static _Atomic bool wired;
static FlutterEngineRunFnPtr native_run;
static FlutterEnginePostRenderThreadTaskFnPtr native_post;
static FlutterRendererConfig observer_renderer;
static FlutterOpenGLRendererConfig original_gl;
static FlutterProjectArgs observer_project;
static FlutterCompositor observer_compositor, original_compositor;
static bool gl_hooks;
static bool m10_hooks, m10_profile, m10_context_check;
static _Atomic bool m10_context_logged;
static void *m10_resolver_data;
static _Atomic bool m10_draw_recorded;

static uint64_t log_m9(const char *name, const char *phase, uint64_t call, int64_t value) {
    uint64_t seq = atomic_fetch_add(&sequence, 1);
    if (seq > M9_LIMIT + 1) return 0;
    if (seq == M9_LIMIT + 1) {
        name = "trace.limit"; phase = "mark"; call = 0; value = 0;
    } else if (!strcmp(phase, "enter")) call = seq;
    struct timespec t = {0};
    clock_gettime(CLOCK_MONOTONIC, &t);
    uint64_t us = (uint64_t)t.tv_sec * 1000000 + (uint64_t)t.tv_nsec / 1000;
    char line[193];
    int n = snprintf(line, sizeof line,
                     "SHIO_M9 seq=%"PRIu64" us=%"PRIu64" pid=%d tid=%d point=%s phase=%s call=%"PRIu64" value=%"PRId64"\n",
                     seq, us, (int)getpid(), (int)gettid(), name, phase, call, value);
    /* The fixture logs this one small record to its own stderr. Never emit
       pointers, filenames, rectangles, shaders, payloads or memory contents. */
    if (n > 0 && (size_t)n < sizeof line) { ssize_t ignored = write(2, line, (size_t)n); (void)ignored; }
    return seq <= M9_LIMIT ? seq : 0;
}

#define SPAN(name, value) log_m9(name, "enter", 0, value)
#define END(name, id, value) do { if (id) log_m9(name, "return", id, value); } while (0)
#define MARK(name, value) log_m9(name, "mark", 0, value)

static bool m9_make_current(void *data) {
    uint64_t id = SPAN("ffi.make_current", 0);
    bool r = original_gl.make_current(data);
    END("ffi.make_current", id, r);
    if (r && m10_context_check && original_gl.gl_proc_resolver &&
        !atomic_exchange(&m10_context_logged, true)) {
        shio_get_string get=(shio_get_string)original_gl.gl_proc_resolver(data,"glGetString");
        struct shio_gl_id i=shio_gl_identity(get);
        char line[144];
        int n=snprintf(line,sizeof line,
            "SHIO_M10_CONTEXT renderer=%s es=%u.%u mesa=%u.%u.%u\n",
            i.renderer,i.es_major,i.es_minor,i.mesa_major,i.mesa_minor,i.mesa_point);
        if (n>0 && (size_t)n<sizeof line) { ssize_t ignored=write(2,line,(size_t)n); (void)ignored; }
    }
    return r;
}

static bool m9_clear_current(void *data) {
    uint64_t id = SPAN("ffi.clear_current", 0);
    bool r = original_gl.clear_current(data);
    END("ffi.clear_current", id, r);
    return r;
}

static void m9_damage(void *data, intptr_t fbo, FlutterDamage *out) {
    uint64_t id = SPAN("ffi.damage", fbo != 0);
    original_gl.populate_existing_damage(data, fbo, out);
    int64_t rects = -1;
    if (out && out->struct_size == sizeof *out && out->num_rects <= 4096)
        rects = (int64_t)out->num_rects;
    END("ffi.damage", id, rects);
    if (fbo != 0 && rects >= 0)
        atomic_store(&damage_tid, gettid());
}

static bool m9_create(const FlutterBackingStoreConfig *cfg, FlutterBackingStore *out, void *data) {
    uint64_t id = SPAN("ffi.target_create", 0);
    bool r = original_compositor.create_backing_store_callback(cfg, out, data);
    END("ffi.target_create", id, r);
    return r;
}

static bool m9_present_gl(void *data, const FlutterPresentInfo *info) {
    uint64_t id = SPAN("ffi.present_gl", 0);
    bool r = original_gl.present_with_info(data, info);
    END("ffi.present_gl", id, r);
    return r;
}

static bool m9_present_view(const FlutterPresentViewInfo *info) {
    uint64_t id = SPAN("ffi.present_view", 0);
    bool r = original_compositor.present_view_callback(info);
    END("ffi.present_view", id, r);
    return r;
}

/* The public PostRenderThreadTask is the same queue the Denial raster
 * sentinel uses. Wrap existing tasks only: no new render task is injected. */
struct task_slot {
    _Atomic bool busy;
    VoidCallback callback;
    void *context;
    uint64_t post;
};
static struct task_slot slots[48];

static void run_existing(void *data) {
    struct task_slot *s = data;
    VoidCallback cb = s->callback;
    void *ctx = s->context;
    uint64_t id = SPAN("raster.task_run", (int64_t)s->post);
    cb(ctx);
    END("raster.task_run", id, 0);
    atomic_store(&s->busy, false);
}

static FlutterEngineResult m9_post(FlutterEngine e, VoidCallback cb, void *data) {
    if (!cb) return native_post(e, cb, data);
    for (size_t i = 0; i < sizeof slots / sizeof slots[0]; ++i) {
        struct task_slot *s = &slots[i];
        bool empty = false;
        if (!atomic_compare_exchange_strong(&s->busy, &empty, true)) continue;
        uint64_t id = SPAN("raster.task_post", 0);
        s->post = id; s->callback = cb; s->context = data;
        FlutterEngineResult r = native_post(e, run_existing, s);
        if (r != kSuccess) atomic_store(&s->busy, false);
        END("raster.task_post", id, r);
        return r;
    }
    MARK("raster.task_unobserved", 0);
    return native_post(e, cb, data);
}

/* Observe selected GLES entry/return boundaries on the actual raster TID.
 * Unlisted functions, other threads, arguments, results and timing policy
 * are passed through. Values are never read from client buffers. */
static bool gl_observed(void) { return atomic_load(&damage_tid) == gettid(); }

#define GLES_VOID(name, signature, args) \
    typedef void (*name##_fn) signature; \
    static _Atomic(name##_fn) name##_original; \
    static void name##_watch signature { \
        uint64_t id = gl_observed() ? SPAN("gl." #name, 0) : 0; \
        atomic_load(&name##_original) args; \
        END("gl." #name, id, 0); \
    }
#define GLES_UINT(name, signature, args) \
    typedef unsigned (*name##_fn) signature; \
    static _Atomic(name##_fn) name##_original; \
    static unsigned name##_watch signature { \
        uint64_t id = gl_observed() ? SPAN("gl." #name, 0) : 0; \
        unsigned r = atomic_load(&name##_original) args; \
        END("gl." #name, id, r); \
        return r; \
    }

GLES_VOID(glBindFramebuffer, (unsigned a, unsigned b), (a, b))
GLES_UINT(glCheckFramebufferStatus, (unsigned a), (a))
GLES_VOID(glFramebufferTexture2D, (unsigned a, unsigned b, unsigned c, unsigned d, int e), (a,b,c,d,e))
GLES_VOID(glBindTexture, (unsigned a, unsigned b), (a,b))
GLES_VOID(glCompileShader, (unsigned a), (a))
GLES_VOID(glLinkProgram, (unsigned a), (a))
GLES_VOID(glClear, (unsigned a), (a))
/* Only M10's first post-damage indexed draw reads standard GL state.
 * Separate metadata before the M9 entry so a state query cannot masquerade
 * as an indexed draw stall. Never read the index pointer or consume errors. */
typedef void (*glDrawElements_fn)(unsigned, int, unsigned, const void *);
static _Atomic(glDrawElements_fn) glDrawElements_original;
static void glDrawElements_watch(unsigned mode, int count, unsigned type, const void *indices) {
    bool observing = gl_observed();
    bool first = observing && m10_hooks && !atomic_exchange(&m10_draw_recorded, true);
    if (first) {
        MARK("m10.state_probe_begin", 0);
        shio_get_string get = (shio_get_string)original_gl.gl_proc_resolver(m10_resolver_data, "glGetString");
        shio_get_integer get_int = (shio_get_integer)original_gl.gl_proc_resolver(m10_resolver_data, "glGetIntegerv");
        shio_is_enabled is_enabled = (shio_is_enabled)original_gl.gl_proc_resolver(m10_resolver_data, "glIsEnabled");
        struct shio_gl_id i = shio_gl_identity(get);
        int vp[4] = {0}, ebo = 0, fbo = 0, vao = 0, program = 0, texture = 0;
        if (get_int && i.es_major >= 2) {
            get_int(0x0BA2, vp);       /* GL_VIEWPORT */
            get_int(0x8895, &ebo);     /* GL_ELEMENT_ARRAY_BUFFER_BINDING */
            get_int(0x8CA6, &fbo);     /* GL_FRAMEBUFFER_BINDING */
            get_int(0x8B8D, &program); /* GL_CURRENT_PROGRAM */
            get_int(0x8069, &texture); /* GL_TEXTURE_BINDING_2D */
            if (i.es_major >= 3) get_int(0x85B5, &vao); /* GL_VERTEX_ARRAY_BINDING */
        }
        unsigned state = 0;
        if (is_enabled && i.es_major >= 2) {
            state = (!!is_enabled(0x0BE2)) | ((!!is_enabled(0x0B71)) << 1) |
                ((!!is_enabled(0x0B90)) << 2) | ((!!is_enabled(0x0C11)) << 3);
        }
        char line[512];
        int n = snprintf(line, sizeof line,
            "SHIO_M10_INPUT pid=%d tid=%d mode=%u count=%d type=%u index_nonzero=%d "
            "ebo=%d fbo=%d vao=%d program=%d texture=%d w=%d h=%d flags=%u "
            "observed=%d renderer=%s es=%u.%u mesa=%u.%u.%u\n",
            (int)getpid(), (int)gettid(), mode, count, type, indices != NULL,
            ebo != 0, fbo != 0, vao != 0, program != 0, texture != 0, vp[2], vp[3], state,
            get != NULL && get_int != NULL && is_enabled != NULL && i.es_major >= 2,
            i.renderer, i.es_major, i.es_minor, i.mesa_major, i.mesa_minor, i.mesa_point);
        if (n > 0 && (size_t)n < sizeof line) { ssize_t ignored = write(2, line, (size_t)n); (void)ignored; }
        MARK("m10.state_probe_end", 0);
    }
    struct shio_perf perf={0};
    if (first && m10_profile) perf=shio_perf_open();
    uint64_t id = observing ? SPAN("gl.glDrawElements", 0) : 0;
    atomic_load(&glDrawElements_original)(mode, count, type, indices);
    END("gl.glDrawElements", id, 0);
    if (first && m10_profile) shio_perf_end(perf);
}
GLES_VOID(glDrawArrays, (unsigned a, int b, int c), (a,b,c))
GLES_VOID(glFlush, (void), ())
GLES_VOID(glFinish, (void), ())
GLES_UINT(glClientWaitSync, (void *sync, unsigned flags, uint64_t time), (sync,flags,time))
GLES_VOID(glWaitSync, (void *sync, unsigned flags, uint64_t time), (sync,flags,time))
#undef GLES_VOID
#undef GLES_UINT

static void *m9_resolve(void *data, const char *name) {
    void *p = original_gl.gl_proc_resolver(data, name);
    if (!p || !name) return p;
#define PROBE(n) do { if (!strcmp(name, #n)) { \
      n##_fn empty = NULL; \
      n##_fn f = (n##_fn)p; \
      if (atomic_compare_exchange_strong(&n##_original, &empty, f)) MARK("resolve." #n, 1); \
      else if (empty != f) { MARK("resolve.changed", 1); return p; } \
      return (void *)n##_watch; \
    } } while (0);
    PROBE(glBindFramebuffer); PROBE(glCheckFramebufferStatus);
    PROBE(glFramebufferTexture2D); PROBE(glBindTexture);
    PROBE(glCompileShader); PROBE(glLinkProgram); PROBE(glClear);
    PROBE(glDrawElements); PROBE(glDrawArrays); PROBE(glFlush);
    PROBE(glFinish); PROBE(glClientWaitSync); PROBE(glWaitSync);
#undef PROBE
    return p;
}

static FlutterEngineResult m9_run(size_t version, const FlutterRendererConfig *rc,
                                 const FlutterProjectArgs *args, void *data, FlutterEngine *out) {
    if (!rc || rc->type != kOpenGL ||
        rc->open_gl.struct_size != sizeof(FlutterOpenGLRendererConfig) ||
        atomic_exchange(&wired, true)) {
        MARK("probe.run_passthrough", 1);
        return native_run(version, rc, args, data, out);
    }
    /* Copy only the validated OpenGL member, not an unknown union size.
       Retain callback storage for the entire life of this disposable process. */
    observer_renderer.type = kOpenGL;
    original_gl = observer_renderer.open_gl = rc->open_gl;
    if (original_gl.make_current) observer_renderer.open_gl.make_current = m9_make_current;
    if (original_gl.clear_current) observer_renderer.open_gl.clear_current = m9_clear_current;
    if (original_gl.present_with_info) observer_renderer.open_gl.present_with_info = m9_present_gl;
    if (original_gl.populate_existing_damage) observer_renderer.open_gl.populate_existing_damage = m9_damage;
    if (gl_hooks && original_gl.gl_proc_resolver) observer_renderer.open_gl.gl_proc_resolver = m9_resolve;
    m10_resolver_data = data;
    const FlutterProjectArgs *ap = args;
    if (args && args->struct_size == sizeof *args && args->compositor &&
        args->compositor->struct_size == sizeof(FlutterCompositor)) {
        observer_project = *args;
        original_compositor = observer_compositor = *args->compositor;
        if (original_compositor.create_backing_store_callback) observer_compositor.create_backing_store_callback = m9_create;
        if (original_compositor.present_view_callback) observer_compositor.present_view_callback = m9_present_view;
        observer_project.compositor = &observer_compositor;
        ap = &observer_project;
    } else {
        MARK("probe.compositor_passthrough", 1);
    }
    MARK("probe.opengl_wired", gl_hooks);
    uint64_t id = SPAN("engine.run", 0);
    FlutterEngineResult r = native_run(version, &observer_renderer, ap, data, out);
    END("engine.run", id, r);
    return r;
}

__attribute__((visibility("default")))
FlutterEngineResult FlutterEngineGetProcAddresses(FlutterEngineProcTable *t) {
    const char *name = getenv("SHIO_M9_REAL_ENGINE");
    if (!name || name[0] != '/' || !t) return kInvalidArguments;
    /* The authorized fixture links an absolute DT_NEEDED. NOLOAD guarantees
       the observer cannot load some other library using this input. */
    void *h = dlopen(name, RTLD_NOW | RTLD_NOLOAD | RTLD_LOCAL);
    if (!h) { MARK("probe.real_engine_missing", 0); return kInternalInconsistency; }
    FlutterEngineResult (*get)(FlutterEngineProcTable *) = dlsym(h, "FlutterEngineGetProcAddresses");
    if (!get || get == FlutterEngineGetProcAddresses) {
        dlclose(h);
        return kInternalInconsistency;
    }
    if (t->struct_size != sizeof *t) {
        MARK("probe.table_passthrough", 1);
        FlutterEngineResult r = get(t);
        dlclose(h);
        return r;
    }
    FlutterEngineResult r = get(t);
    if (r == kSuccess && t->Run && t->PostRenderThreadTask) {
        const char *g = getenv("SHIO_M9_GL_HOOKS");
        gl_hooks = g && !strcmp(g, "1");
        const char *m10 = getenv("SHIO_M10");
        m10_hooks = m10 && !strcmp(m10, "1");
        const char *mp = getenv("SHIO_M10_PROFILE");
        m10_profile = m10_hooks && mp && !strcmp(mp, "1");
        const char *mc = getenv("SHIO_M10_CONTEXT_CHECK");
        m10_context_check = m10_hooks && mc && !strcmp(mc, "1");
        native_run = t->Run;
        native_post = t->PostRenderThreadTask;
        t->Run = m9_run;
        t->PostRenderThreadTask = m9_post;
        MARK("probe.table_wired", 1);
    }
    dlclose(h);
    return r;
}
