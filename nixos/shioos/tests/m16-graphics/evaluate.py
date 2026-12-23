"""Adjudicate read-only comparative evidence; absence of evidence is never native success."""
import argparse
import json
from pathlib import Path

NATIVE = "EGL_ANDROID_native_fence_sync"
PRESENT_KEYS = ("ready_with_fence","fence_signals","real_submissions","physical_presentations")
CAPS = {"CapInh","CapPrm","CapEff","CapBnd","CapAmb"}


def identity(o):
    c=o.get("caps")
    return (o.get("uid")==o.get("gid")==15008 and isinstance(c,dict)
            and set(c)==CAPS and all(type(v) is int and v==0 for v in c.values())
            and o.get("groups") in ([],[15008]) and o.get("no_new_privs") is True)


def basic(o):
    return (identity(o) and o.get("rendered") is True and
            o.get("egl_platform")=="GBM/0x31d7" and o.get("gbm_backend")=="drm" and
            o.get("drm_node") in {"/dev/dri/renderD128","/dev/dri/card0"} and o.get("drm_kernel_driver") in {"virtio_gpu","virtio-pci"} and
            "EGL_KHR_fence_sync" in o.get("egl_display_extensions",[]) and not o.get("probe_error"))


def positive(o):
    f=o.get("kernel_sync_file")
    return (basic(o) and o.get("native_extension") is True and
            NATIVE in o.get("egl_display_extensions",[]) and
            o.get("native_sync_created") is True and o.get("ordinary_sync_created") is False and
            isinstance(f,dict) and type(f.get("fences_final")) is int and f["fences_final"]>0
            and f.get("status_final")==1 and f.get("pollin") is True
            and o.get("udmabuf",{}).get("open")=="okay")


def negative(o):
    return (basic(o) and o.get("native_extension") is False and
            NATIVE not in o.get("egl_display_extensions",[]) and
            o.get("ordinary_sync_created") is True and o.get("native_sync_created") is False and
            "kernel_sync_file" not in o)


def against_same_choice(a,b):
    keys=("uid","gid","caps","groups","no_new_privs","drm_node","drm_kernel_driver",
          "drm_caps","egl_platform","egl_version","egl_vendor","gbm_backend",
          "egl_display_driver","renderer","gles_version","driver_request")
    return (a.get("driver_request")==b.get("driver_request")=="default-llvmpipe"
            and str(a.get("renderer","")).startswith("llvmpipe")
            and all(k in a and k in b and a[k]==b[k] for k in keys))


def completed_guest(o):
    return (o.get("qemu_rc")==0 and
            o.get("sha_unchanged") is True and o.get("all_drives_readonly") is True and
            o.get("clean_poweroff") is True and o.get("real_switch_root") is True and
            o.get("host_network_to_guest") is False)


def enough(o):
    return completed_guest(o) and o.get("matrix_task_exit")==0


def assess(o):
    usable={}
    for r in o.get("measurements", []):
        if r.get("phase") in usable:
            raise ValueError("duplicate phase")
        usable[r.get("phase")]=r
    yes=[r for r in usable.values() if positive(r)]
    no=[r for r in usable.values() if negative(r)]
    pairs=[
        {"negative":a["phase"],"positive":b["phase"],"only_known_access_diff": {
            "negative":a.get("udmabuf",{}).get("open"),"positive":b.get("udmabuf",{}).get("open")},
         "same_egl_gbm_driver_render_node":True}
        for a in no for b in yes if against_same_choice(a,b) and
        a.get("udmabuf",{}).get("open") in {"ENOENT","EACCES","EPERM","not-char-device"}]
    return {"suite_closed": enough(o), "usable_positive":[p["phase"] for p in yes],
            "usable_negative":[p["phase"] for p in no],"matched_access_contrasts":pairs,
            "native_support_under_existing_seat_verified":completed_guest(o) and
            any(p.get("seat",{}).get("Active")=="yes" for p in yes),
            "historical_M14b_acl_or_udev_state_proven":False,
            "physical_device_verified":False}


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("evidence",type=Path)
    args=ap.parse_args()
    print(json.dumps(assess(json.loads(args.evidence.read_text())),ensure_ascii=False,indent=2,sort_keys=True))
