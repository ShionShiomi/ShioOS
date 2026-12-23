"""Non-root GBM/EGL/native-sync functional probe for the offline ARM64 VM."""
import argparse
import ctypes as C
import errno
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import select
import stat
import struct
import subprocess
import sys
from contextlib import contextmanager

P, I, U, F = C.c_void_p, C.c_int, C.c_uint, C.c_float
STR, PI, PU = C.c_char_p, C.POINTER(I), C.POINTER(U)
NATIVE = "EGL_ANDROID_native_fence_sync"
SYNC_INFO = struct.Struct("=32siIIIQ")
SYNC_IOC_FILE_INFO = (3 << 30) | (SYNC_INFO.size << 16) | (ord(">") << 8) | 4
DRM_DEVICE = re.compile(r"/dev/dri/(card|renderD)[0-9]+\Z")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fn(lib, name, ret, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = ret, args
    return f


def arr(*xs):
    return (I * len(xs))(*xs)


def strings(raw):
    return [] if raw is None else sorted(raw.decode("ascii").split())


def node_path(raw):
    decoded = raw.decode("ascii") if raw else None
    return decoded if decoded and DRM_DEVICE.fullmatch(decoded) else None


def sync_info(fd):
    data = bytearray(SYNC_INFO.size)
    fcntl.ioctl(fd, SYNC_IOC_FILE_INFO, data, True)
    _, status, flags, count, pad, _ = SYNC_INFO.unpack(data)
    require(flags == pad == 0, "unexpected kernel sync_file metadata")
    return status, count


def device_access(path):
    try:
        st = Path(path).stat()
    except FileNotFoundError:
        return {"node": False, "open": "ENOENT"}
    result = {"node": stat.S_ISCHR(st.st_mode),
              "mode": f"{stat.S_IMODE(st.st_mode):04o}", "owner": st.st_uid,
              "group": st.st_gid, "rdev": f"{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}"}
    if not result["node"]:
        return dict(result, open="not-char-device")
    try:
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NOCTTY)
    except OSError as e:
        return dict(result, open=errno.errorcode.get(e.errno, "unknown"))
    os.close(fd)
    return dict(result, open="okay")


def guest_identity(expected_uid=15008, seat_gid=None):
    status = dict(co.split(":", 1) for co in Path("/proc/self/status").read_text().splitlines()
                  if ":" in co)
    require(platform.machine() == "aarch64" and platform.release() == "6.18.68"
            and Path("/proc/1/comm").read_text().strip() == "systemd"
            and [p.name for p in Path("/sys/class/net").iterdir()] == ["lo"],
            "not the supported isolated ARM64 QEMU guest")
    require(subprocess.check_output(["systemd-detect-virt", "--vm"], text=True).strip() == "qemu",
            "not generic QEMU")
    require(os.getuid() == os.geteuid() == os.getgid() == os.getegid() == expected_uid,
            "unexpected fixture identity or privilege")
    flags = {k: int(status[k], 16) for k in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")}
    groups=set(os.getgroups())
    expected={expected_uid}
    if seat_gid is not None:
        require(type(seat_gid) is int and 0<seat_gid!=expected_uid and seat_gid in groups,
                "not the already-installed dedicated seatd group")
        expected.add(seat_gid)
    require(not any(flags.values()) and status["NoNewPrivs"].strip() == "1"
            and groups <= expected, "unexpected capabilities or group access")
    sess = os.environ.get("XDG_SESSION_ID")
    props = {}
    if sess:
        require(re.fullmatch(r"[a-zA-Z0-9]{1,24}", sess), "unexpected session identifier")
        query = subprocess.run(["loginctl", "show-session", sess,
                                "-p", "Active", "-p", "Remote", "-p", "Seat",
                                "-p", "VTNr", "-p", "Class", "-p", "Type"],
                               text=True, stdin=subprocess.DEVNULL,
                               capture_output=True, check=False, timeout=8)
        if query.returncode == 0:
            props = dict(line.split("=", 1) for line in query.stdout.splitlines() if "=" in line)
    # Do not serialize session IDs or environment values.
    return {"uid": os.geteuid(), "gid": os.getegid(), "caps": flags,
            "no_new_privs": True, "groups": sorted(os.getgroups()), "seat": props}


def fixture_seat_group():
    p=Path("/run/shio-m17/seat-gid")
    s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_mode & 0o222==0,
            "not a trusted, read-only seat group record")
    v=p.read_text("ascii").strip()
    require(re.fullmatch(r"[1-9][0-9]{0,8}",v), "invalid seat group record")
    return int(v)


def configure_env(mesa, software):
    # Requests the documented Mesa driver configuration, not fake extensions.
    os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    os.environ["MESA_LOADER_DRIVER_OVERRIDE"] = "kms_swrast"
    os.environ["LIBGL_DRIVERS_PATH"] = str(mesa / "lib/dri")
    os.environ["__EGL_VENDOR_LIBRARY_DIRS"] = str(mesa / "share/glvnd/egl_vendor.d")
    os.environ.pop("EGL_PLATFORM", None)
    os.environ.pop("GALLIUM_DRIVER", None)
    if software == "softpipe":
        os.environ["GALLIUM_DRIVER"] = "softpipe"


@contextmanager
def broker_fd(node):
    """Use the same existing seatd API and virtual GPU node as released Denial."""
    require(node == "/dev/dri/card0", "only the generic virtio DRM primary is brokered")
    os.environ["LIBSEAT_BACKEND"] = "seatd"
    os.environ["SEATD_SOCK"] = "/run/seatd.sock"
    lib=C.CDLL("/nix/store/9yirvm10i2av0hhh7gfy337i3h0lhbp9-seatd-0.9.3/lib/libseat.so.1",
               use_errno=True)
    cb=C.CFUNCTYPE(None,P,P)
    state={"enabled":False}
    disable=fn(lib,"libseat_disable_seat",I,P)
    @cb
    def on_enable(seat,data):
        state["enabled"]=True
    @cb
    def on_disable(seat,data):
        state["enabled"]=False
        disable(seat)
    class Listener(C.Structure):
        _fields_=[("enable_seat",cb),("disable_seat",cb)]
    listener=Listener(on_enable,on_disable)
    open_seat=fn(lib,"libseat_open_seat",P,C.POINTER(Listener),P)
    close_seat=fn(lib,"libseat_close_seat",I,P)
    open_device=fn(lib,"libseat_open_device",I,P,STR,PI)
    close_device=fn(lib,"libseat_close_device",I,P,I)
    dispatch=fn(lib,"libseat_dispatch",I,P,I)
    h=open_seat(C.byref(listener),None)
    require(h,"the standard isolated seatd did not open the test seat")
    found=I(-1)
    slot=-1
    try:
        for _ in range(8):
            if state["enabled"]: break
            require(dispatch(h,1200)>=0,"seatd dispatch failed")
        require(state["enabled"],"seatd did not activate the test VT")
        slot=open_device(h,node.encode("ascii"),C.byref(found))
        require(slot>=0 and found.value>=0, "standard seatd did not provide the virtual primary DRM fd")
        yield found.value
    finally:
        if slot>=0:
            close_device(h,slot)
        if found.value>=0:
            try: os.close(found.value)
            except OSError as e:
                if e.errno!=errno.EBADF: raise
        close_seat(h)


@contextmanager
def direct_fd(node):
    fd=os.open(node,os.O_RDWR|os.O_CLOEXEC|os.O_NOCTTY)
    try: yield fd
    finally: os.close(fd)


def measure(obj, node, fd, glvnd, gbm, drm, software):
    egl = C.CDLL(str(glvnd / "lib/libEGL.so.1"))
    gles = C.CDLL(str(glvnd / "lib/libGLESv2.so.2"))
    gbm_lib = C.CDLL(str(gbm / "lib/libgbm.so.1"))
    drm_lib = C.CDLL(str(drm / "lib/libdrm.so.2"))
    get_proc = fn(egl, "eglGetProcAddress", P, STR)
    get_error = fn(egl, "eglGetError", I)
    query = fn(egl, "eglQueryString", STR, P, I)
    initialize = fn(egl, "eglInitialize", U, P, PI, PI)
    terminate = fn(egl, "eglTerminate", U, P)
    bind_api = fn(egl, "eglBindAPI", U, I)
    create_context = fn(egl, "eglCreateContext", P, P, P, P, PI)
    destroy_context = fn(egl, "eglDestroyContext", U, P, P)
    make_current = fn(egl, "eglMakeCurrent", U, P, P, P, P)
    choose_config = fn(egl, "eglChooseConfig", U, P, PI, C.POINTER(P), I, PI)
    create_gbm = fn(gbm_lib, "gbm_create_device", P, I)
    destroy_gbm = fn(gbm_lib, "gbm_device_destroy", None, P)
    backend_gbm = fn(gbm_lib, "gbm_device_get_backend_name", STR, P)
    get_cap = fn(drm_lib, "drmGetCap", I, I, C.c_uint64, C.POINTER(C.c_uint64))

    def get(name, result, *args):
        ptr = get_proc(name.encode("ascii"))
        require(ptr, name + " unavailable")
        return C.CFUNCTYPE(result, *args)(ptr)

    def echeck(value, name):
        if not value:
            # Only this independent probe reads its own EGL error state.
            raise ValueError(f"{name} failed: EGL 0x{get_error():04x}")
        return value

    gdev = disp = ctx = sync = out = None
    try:
        path = Path("/sys/class/drm") / Path(node).name / "device/driver"
        obj["drm_transport"] = path.resolve(strict=True).name
        # sysfs is the parent transport (virtio-pci), not necessarily the
        # DRM kernel driver's UAPI name (virtio_gpu). Query the actual FD.
        class DrmVersion(C.Structure):
            _fields_=[("major",I),("minor",I),("patchlevel",I),
                      ("name_len",I),("name",P),("date_len",I),("date",P),("desc_len",I),("desc",P)]
        get_version=fn(drm_lib,"drmGetVersion",C.POINTER(DrmVersion),I)
        free_version=fn(drm_lib,"drmFreeVersion",None,C.POINTER(DrmVersion))
        v=get_version(fd)
        require(v,"the opened fd did not identify a DRM kernel driver")
        try:
            d=v.contents
            require(0 < d.name_len <= 128 and bool(d.name), "unexpected DRM version metadata")
            obj["drm_kernel_driver"] = C.string_at(d.name,d.name_len).decode("ascii")
            obj["drm_kernel_driver_version"] = [d.major,d.minor,d.patchlevel]
        finally:
            free_version(v)
        obj["drm_node"] = node
        obj["drm_caps"] = {}
        for name, cap in (("prime", 0x5), ("syncobj", 0x13), ("syncobj_timeline", 0x14)):
            val = C.c_uint64()
            rc = get_cap(fd, cap, C.byref(val))
            obj["drm_caps"][name] = {"return": rc, "value": val.value if rc == 0 else None}
        gdev = create_gbm(fd)
        require(gdev, "failed creating gbm_device")
        obj["gbm_backend"] = backend_gbm(gdev).decode("ascii")
        clients = strings(query(None, 0x3055))
        obj["client_gbm_platform_ext"] = sorted(set(clients) & {"EGL_KHR_platform_gbm", "EGL_MESA_platform_gbm"})
        require(obj["client_gbm_platform_ext"], "EGL does not support the GBM platform")
        platform_display = get("eglGetPlatformDisplayEXT", P, U, P, PI)
        disp = echeck(platform_display(0x31D7, gdev, arr(0x3038)), "eglGetPlatformDisplayEXT(GBM)")
        obj["egl_platform"] = "GBM/0x31d7"
        maj, minor = I(), I()
        echeck(initialize(disp, C.byref(maj), C.byref(minor)), "eglInitialize")
        obj["egl_version"] = f"{maj.value}.{minor.value}"
        obj["egl_vendor"] = query(disp, 0x3053).decode("ascii")
        exts = strings(query(disp, 0x3055))
        require(all(re.fullmatch(r"EGL_[A-Za-z0-9_]+", v) for v in exts), "invalid EGL extension string")
        obj["egl_display_extensions"] = exts
        obj["native_extension"] = NATIVE in exts
        if "EGL_MESA_query_driver" in exts:
            driver = get("eglGetDisplayDriverName", STR, P)(disp)
            obj["egl_display_driver"] = driver.decode("ascii") if driver else None
        if {"EGL_EXT_device_base", "EGL_EXT_device_query"} & set(clients):
            d = C.c_ssize_t()
            query_da = get("eglQueryDisplayAttribEXT", U, P, I, C.POINTER(C.c_ssize_t))
            if query_da(disp, 0x322C, C.byref(d)) and d.value:
                prop = get("eglQueryDeviceStringEXT", STR, P, I)
                obj["egl_drm_primary"] = node_path(prop(d.value, 0x3233))
                obj["egl_drm_render"] = node_path(prop(d.value, 0x3377))
            else:
                obj["egl_device_query_error"] = f"0x{get_error():04x}"

        echeck(bind_api(0x30A0), "eglBindAPI GLES")
        cfg, count = P(), I()
        echeck(choose_config(disp, arr(0x3040, 4, 0x3033, -1, 0x3038),
                             C.byref(cfg), 1, C.byref(count)), "eglChooseConfig")
        require(count.value >= 1 and cfg.value, "no GLES2 EGL config")
        ctx = echeck(create_context(disp, cfg, None, arr(0x3098, 2, 0x3038)), "eglCreateContext")
        echeck(make_current(disp, None, None, ctx), "eglMakeCurrent without default surface")
        gl_string = fn(gles, "glGetString", STR, U)
        obj["renderer"] = gl_string(0x1F01).decode("ascii")
        obj["gles_version"] = gl_string(0x1F02).decode("ascii")
        tex, fbo = U(), U()
        fn(gles, "glGenTextures", None, I, PU)(1, C.byref(tex))
        fn(gles, "glBindTexture", None, U, U)(0x0DE1, tex)
        fn(gles, "glTexImage2D", None, U, I, I, I, I, I, U, U, P)(
            0x0DE1, 0, 0x1908, 8, 8, 0, 0x1908, 0x1401, None)
        fn(gles, "glGenFramebuffers", None, I, PU)(1, C.byref(fbo))
        fn(gles, "glBindFramebuffer", None, U, U)(0x8D40, fbo)
        fn(gles, "glFramebufferTexture2D", None, U, U, U, U, I)(0x8D40, 0x8CE0, 0x0DE1, tex, 0)
        status = fn(gles, "glCheckFramebufferStatus", U, U)(0x8D40)
        require(status == 0x8CD5, f"incomplete control framebuffer: 0x{status:04x}")
        fn(gles, "glClearColor", None, F, F, F, F)(0.25, 0.5, 0.75, 1.0)
        fn(gles, "glClear", None, U)(0x4000)
        if "EGL_KHR_fence_sync" in exts:
            create_sync = get("eglCreateSyncKHR", P, P, U, PI)
            destroy_sync = get("eglDestroySyncKHR", U, P, P)
            sync_type = 0x3144 if obj["native_extension"] else 0x30F9
            sync = echeck(create_sync(disp, sync_type, arr(0x3038)), "eglCreateSyncKHR")
            fn(gles, "glFlush", None)()
            obj["native_sync_created"] = obj["native_extension"]
            obj["ordinary_sync_created"] = not obj["native_extension"]
            if obj["native_extension"]:
                dupe = get("eglDupNativeFenceFDANDROID", I, P, P)
                out = dupe(disp, sync)
                if out < 0:
                    obj["egl_own_export_error"] = f"0x{get_error():04x}"
                else:
                    # An EGL success boolean or an arbitrary pollable fd is not enough:
                    # ioctl must be accepted by Linux's fd-specific sync_file driver.
                    prior, fences = sync_info(out)
                    poll = select.poll()
                    poll.register(out, select.POLLIN)
                    events = poll.poll(3000)
                    after, after_count = sync_info(out)
                    obj["kernel_sync_file"] = {"status_initial": prior, "status_final": after,
                                               "fences": fences, "fences_final": after_count,
                                               "pollin": any((ev & select.POLLIN) and not
                                                             (ev & (select.POLLERR | select.POLLNVAL))
                                                             for _, ev in events)}
        pixel = (C.c_uint8 * 4)()
        fn(gles, "glReadPixels", None, I, I, I, I, U, U, P)(4, 4, 1, 1, 0x1908, 0x1401, C.byref(pixel))
        gl_error = fn(gles, "glGetError", U)()
        require(gl_error == 0, f"control GLES error 0x{gl_error:04x}")
        obj["pixel"] = list(pixel)
        require(all(abs(a - e) <= 1 for a, e in zip(obj["pixel"], (64, 128, 191, 255))),
                "control FBO did not produce the intended content")
        obj["rendered"] = True
        obj["driver_request"] = software
    finally:
        if out is not None and out >= 0:
            os.close(out)
        if sync:
            destroy_sync(disp, sync)
        if ctx:
            make_current(disp, None, None, None)
            destroy_context(disp, ctx)
        if disp:
            terminate(disp)
        if gdev:
            destroy_gbm(gdev)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", choices=("no-local-seat", "m14-pam", "normal-seat", "softpipe-control", "desktop", "device-hidden-control"))
    ap.add_argument("--node", choices=("/dev/dri/renderD128", "/dev/dri/card0"), default="/dev/dri/renderD128")
    ap.add_argument("--broker",action="store_true")
    ap.add_argument("--mesa", type=Path, required=True)
    ap.add_argument("--glvnd", type=Path, required=True)
    ap.add_argument("--gbm", type=Path, required=True)
    ap.add_argument("--drm", type=Path, required=True)
    a = ap.parse_args()
    o = {"phase": a.phase, "driver_request": "softpipe" if a.phase == "softpipe-control" else "default-llvmpipe"}
    ret = 0
    try:
        o.update(guest_identity(seat_gid=fixture_seat_group()))
        o["udmabuf"] = device_access("/dev/udmabuf")
        o["udmabuf_kernel_node"] = Path("/sys/class/misc/udmabuf").is_dir()
        o["drm_primary_access"] = device_access("/dev/dri/card0")
        o["render_node_access"] = device_access("/dev/dri/renderD128")
        configure_env(a.mesa, o["driver_request"])
        o["drm_fd_route"]="existing-seatd-lease" if a.broker else "direct-render-node"
        with (broker_fd(a.node) if a.broker else direct_fd(a.node)) as fd:
            measure(o, a.node, fd, a.glvnd, a.gbm, a.drm, o["driver_request"])
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        o["probe_error"] = str(exc).splitlines()[0][:250]
        ret = 66
    print("M15_EGL=" + json.dumps(o, sort_keys=True, separators=(",", ":")), flush=True)
    return ret


if __name__ == "__main__":
    sys.exit(main())
