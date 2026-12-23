/* Small explicit GLES observation subset. No GL object ids, pointers, or
 * client memory leave the process. Rely only on existing current contexts. */
#ifndef SHIO_M10_GL_OBSERVATION_H
#define SHIO_M10_GL_OBSERVATION_H
#include <stdio.h>
#include <string.h>
typedef const unsigned char *(*shio_get_string)(unsigned);
typedef void (*shio_get_integer)(unsigned, int *);
typedef unsigned char (*shio_is_enabled)(unsigned);

struct shio_gl_id {
    const char *renderer;
    unsigned es_major, es_minor, mesa_major, mesa_minor, mesa_point;
};

static inline struct shio_gl_id shio_gl_identity(shio_get_string get) {
    struct shio_gl_id x = {.renderer = "other"};
    if (!get) return x;
    const char *r = (const char *)get(0x1F01); /* GL_RENDERER */
    const char *v = (const char *)get(0x1F02); /* GL_VERSION */
    if (r && !strncmp(r, "llvmpipe", 8)) x.renderer = "llvmpipe";
    else if (r && !strncmp(r, "softpipe", 8)) x.renderer = "softpipe";
    if (v) {
        if (sscanf(v, "OpenGL ES %u.%u", &x.es_major, &x.es_minor) != 2)
            x.es_major = x.es_minor = 0;
        const char *m = strstr(v, " Mesa ");
        if (!m || sscanf(m + 6, "%u.%u.%u", &x.mesa_major, &x.mesa_minor, &x.mesa_point) != 3)
            x.mesa_major = x.mesa_minor = x.mesa_point = 0;
    }
    return x;
}
#endif
