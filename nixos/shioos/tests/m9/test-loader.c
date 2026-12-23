/* Loader-only test on the pinned real vendor engine; no desktop is started. */
#include "embedder.h"
#include <assert.h>
#include <dlfcn.h>
#include <stdio.h>
int main(int argc, char **argv) {
    assert(argc == 2);
    void *h=dlopen(argv[1],RTLD_LOCAL|RTLD_NOW);
    if (!h) { fprintf(stderr,"observer dlopen: %s\n",dlerror()); return 2; }
    const char *expect[]={"DenialFlutterEngineRenderOutputs","DenialFlutterEngineRenderOutputsWithCompletion",
        "DenialFlutterEngineSetRenderOutputs","DenialFlutterEngineSetSceneComposer",
        "DenialFlutterEngineRequestFrameForExternalTextures","DenialFlutterEngineScheduleFrameForExternalTextures",
        "DenialFlutterEngineSetExternalTextureGlStateCallback","DenialFlutterEngineSetExternalTexturePresentationCallback",
        "DenialFlutterEngineSetSceneChangeCallback"};
    for (size_t i=0;i<sizeof expect/sizeof expect[0]; ++i) assert(dlsym(h,expect[i]));
    FlutterEngineResult (*get)(FlutterEngineProcTable *)=dlsym(h,"FlutterEngineGetProcAddresses");
    assert(get);
    FlutterEngineProcTable t={.struct_size=sizeof t};
    assert(get(&t)==kSuccess && t.Run && t.PostRenderThreadTask && t.Shutdown);
    puts("real vendor engine ABI table and nine existing Denial exports resolved; no desktop was started");
    dlclose(h);
    return 0;
}
