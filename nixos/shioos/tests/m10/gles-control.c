/* Independent offscreen synthetic GLES indexed draw. Never opens a KMS
 * primary device. No Flutter, Denial, DMA-BUF handoff, fences or scanout. */
#include "gl-observation.h"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* Keep build dependencies to Khronos headers and the standard libgbm ABI. */
struct gbm_device;
extern struct gbm_device *gbm_create_device(int fd);
extern void gbm_device_destroy(struct gbm_device *gbm);

static const char *route;
static void fail(const char *step, int code, unsigned status) {
    printf("M10_CONTROL route=%s status=%s code=%u\n", route, step, status);
    exit(code);
}

static unsigned number(const char *s, unsigned max) {
    unsigned v = 0;
    if (!*s) fail("input", 2, 0);
    for (const char *p=s; *p; ++p) {
        if (*p < '0' || *p > '9' || v > max/10)
            fail("input", 2, 0);
        v = v*10 + (unsigned)(*p-'0');
    }
    if (v>max) fail("input",2,0);
    return v;
}

static uint64_t micros(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t) != 0) fail("clock", 2, 0);
    return 1000000*(uint64_t)t.tv_sec + (uint64_t)t.tv_nsec/1000;
}

static GLuint shader(GLenum type, const char *source) {
    GLuint id=glCreateShader(type);
    glShaderSource(id,1,&source,NULL);
    glCompileShader(id);
    GLint ok=GL_FALSE;
    glGetShaderiv(id,GL_COMPILE_STATUS,&ok);
    if (!ok) fail("shader",1,(unsigned)type);
    return id;
}

static void glcheck(const char *s) {
    GLenum e=glGetError();
    if (e!=GL_NO_ERROR) fail(s,1,e);
}

int main(int argc, char **argv) {
    setvbuf(stdout,NULL,_IOLBF,0);
    if (argc!=8) return 2;
    bool gbm=!strcmp(argv[1],"gbm");
    route=gbm?"gbm":"surfaceless";
    if (!gbm && strcmp(argv[1],route)) fail("unknown-route",2,0);
    unsigned w=number(argv[2],2048), h=number(argv[3],2048), count=number(argv[4],32768);
    unsigned mode=number(argv[5],6), type=number(argv[6],0x1405), flags=number(argv[7],15);
    unsigned width = type==GL_UNSIGNED_BYTE?1: type==GL_UNSIGNED_SHORT?2: type==GL_UNSIGNED_INT?4:0;
    if (w<16 || h<16 || count<3 || !width ||
        (mode!=GL_TRIANGLES && mode!=GL_TRIANGLE_STRIP))
        fail("unmodeled-input",2,0);
    if (mode==GL_TRIANGLES && count%3) fail("triangle-count",2,0);
    int fd=-1;
    struct gbm_device *device=NULL;
    if (gbm) {
        struct stat st;
        fd=open("/dev/dri/renderD128",O_RDWR|O_CLOEXEC|O_NOFOLLOW);
        if (fd<0 || fstat(fd,&st)<0 || !S_ISCHR(st.st_mode)) fail("render-node-unavailable",77,0);
        device=gbm_create_device(fd);
        if (!device) fail("gbm-create-unavailable",77,0);
    }
    EGLDisplay display=eglGetPlatformDisplay(gbm?EGL_PLATFORM_GBM_KHR:EGL_PLATFORM_SURFACELESS_MESA,
                                             device,NULL);
    EGLint major,minor;
    if (display==EGL_NO_DISPLAY || !eglInitialize(display,&major,&minor))
        fail("egl-init-unavailable",77,(unsigned)eglGetError());
    EGLint conf[]={EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,EGL_SURFACE_TYPE,0,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_NONE};
    EGLConfig config;
    EGLint n=0;
    if (!eglBindAPI(EGL_OPENGL_ES_API) || !eglChooseConfig(display,conf,&config,1,&n) || n!=1)
        fail("egl-es3-unavailable",77,(unsigned)eglGetError());
    EGLint ca[]={EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLContext ctx=eglCreateContext(display,config,EGL_NO_CONTEXT,ca);
    if (ctx==EGL_NO_CONTEXT || !eglMakeCurrent(display,EGL_NO_SURFACE,EGL_NO_SURFACE,ctx))
        fail("egl-context-unavailable",77,(unsigned)eglGetError());
    struct shio_gl_id id=shio_gl_identity(glGetString);
    if (id.es_major<3) fail("not-gles3",77,0);
    printf("M10_CONTROL route=%s status=context renderer=%s es=%u.%u mesa=%u.%u.%u "
           "egl=%d.%d w=%u h=%u count=%u mode=%u type=%u flags=%u uid=%lu\n",
        route,id.renderer,id.es_major,id.es_minor,id.mesa_major,id.mesa_minor,id.mesa_point,
        major,minor,w,h,count,mode,type,flags,(unsigned long)geteuid());

    GLuint vbo,ebo,tex[2],fbo,ds;
    glBindVertexArray(0);
    glGenBuffers(1,&vbo);
    glBindBuffer(GL_ARRAY_BUFFER,vbo);
    const GLfloat vertices[][4]={{-1,-1,0,0},{1,-1,1,0},{-1,1,0,1},{1,1,1,1}};
    glBufferData(GL_ARRAY_BUFFER,sizeof vertices,vertices,GL_STATIC_DRAW);
    glVertexAttribPointer(0,2,GL_FLOAT,GL_FALSE,4*sizeof(GLfloat),(const void*)0);
    glVertexAttribPointer(1,2,GL_FLOAT,GL_FALSE,4*sizeof(GLfloat),(const void*)(2*sizeof(GLfloat)));
    glEnableVertexAttribArray(0);
    glEnableVertexAttribArray(1);
    glGenBuffers(1,&ebo);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,ebo);
    const unsigned tris[]={0,1,2,2,1,3};
    /* The observed EBO used a nonzero index argument. Use known dummy
     * padding, not the desktop's pointer/byte offset or original data. */
    const unsigned padding=3;
    void *indices=calloc(count+padding,width);
    if (!indices) fail("allocation",1,0);
    for (unsigned j=0;j<count;++j) {
        unsigned v=mode==GL_TRIANGLES?tris[j%6]:j%4;
        if (width==1) ((uint8_t*)indices)[j+padding]=v;
        else if (width==2) ((uint16_t*)indices)[j+padding]=v;
        else ((uint32_t*)indices)[j+padding]=v;
    }
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,(GLsizeiptr)((count+padding)*width),indices,GL_STATIC_DRAW);
    free(indices);

    glGenTextures(2,tex);
    glBindTexture(GL_TEXTURE_2D,tex[0]);
    glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,w,h);
    glGenFramebuffers(1,&fbo);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex[0],0);
    glGenRenderbuffers(1,&ds);
    glBindRenderbuffer(GL_RENDERBUFFER,ds);
    glRenderbufferStorage(GL_RENDERBUFFER,GL_DEPTH24_STENCIL8,w,h);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER,GL_DEPTH_STENCIL_ATTACHMENT,GL_RENDERBUFFER,ds);
    GLenum fbo_status=glCheckFramebufferStatus(GL_FRAMEBUFFER);
    if (fbo_status!=GL_FRAMEBUFFER_COMPLETE) fail("fbo",1,fbo_status);
    glBindTexture(GL_TEXTURE_2D,tex[1]);
    glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,1,1);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
    const char *vs="#version 300 es\n"
      "layout(location=0) in vec2 a; layout(location=1) in vec2 uv; out vec2 v;\n"
      "void main(){v=uv;gl_Position=vec4(a,0.0,1.0);}\n";
    const char *fs="#version 300 es\nprecision mediump float;\n"
      "in vec2 v; uniform sampler2D t; out vec4 pixel;\n"
      "void main(){pixel=texture(t,v);}\n";
    GLuint vsh=shader(GL_VERTEX_SHADER,vs), fsh=shader(GL_FRAGMENT_SHADER,fs), prog=glCreateProgram();
    glAttachShader(prog,vsh);
    glAttachShader(prog,fsh);
    glLinkProgram(prog);
    GLint linked=GL_FALSE;
    glGetProgramiv(prog,GL_LINK_STATUS,&linked);
    if (!linked) fail("link",1,0);
    glUseProgram(prog);
    glUniform1i(glGetUniformLocation(prog,"t"),0);
    glViewport(0,0,w,h);
    glScissor(0,0,w,h);
    if (flags&1) { glEnable(GL_BLEND); glBlendFunc(GL_ONE,GL_ZERO); }
    if (flags&2) { glEnable(GL_DEPTH_TEST); glDepthFunc(GL_LEQUAL); }
    if (flags&4) { glEnable(GL_STENCIL_TEST); glStencilFunc(GL_ALWAYS,0,0xff); }
    if (flags&8) glEnable(GL_SCISSOR_TEST);
    glcheck("setup");
    const uint8_t colors[][4]={{201,35,19,255},{37,217,79,255}};
    for (size_t j=0;j<2;++j) {
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,1,1,GL_RGBA,GL_UNSIGNED_BYTE,colors[j]);
        glClearColor(0,0,0,1);
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT|GL_STENCIL_BUFFER_BIT);
        printf("M10_CONTROL route=%s status=enter pass=%zu\n",route,j+1);
        uint64_t entered=micros();
        glDrawElements(mode,count,type,(const void *)(uintptr_t)(padding*width));
        uint64_t returned=micros();
        glcheck("draw");
        uint8_t pixel[4];
        glReadPixels(w/2-1,h/2-1,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
        glcheck("read");
        if (memcmp(pixel,colors[j],sizeof pixel)) fail("pixel-mismatch",1,0);
        printf("M10_CONTROL route=%s status=pixel pass=%zu rgb=%u,%u,%u draw_us=%llu readback_us=%llu\n",
            route,j+1,pixel[0],pixel[1],pixel[2],(unsigned long long)(returned-entered),
            (unsigned long long)(micros()-returned));
    }
    eglMakeCurrent(display,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(display,ctx);
    eglTerminate(display);
    if (device) gbm_device_destroy(device);
    if (fd>=0) close(fd);
    printf("M10_CONTROL route=%s status=success\n",route);
    return 0;
}
