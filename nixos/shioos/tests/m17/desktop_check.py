"""Strict same-user Wayland, fenced KMS and read-only MCP proof for M17."""
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import time

# -I intentionally omits the script directory from sys.path. Load only the
# known sibling from the checked, immutable fixture, without relaxing -I.
_egl = runpy.run_path(str(Path(__file__).resolve().with_name("egl_probe.py")))
guest_identity = _egl["guest_identity"]
fixture_seat_group = _egl["fixture_seat_group"]
NATIVE, require = _egl["NATIVE"], _egl["require"]

B = Path("/mnt/shio-m17")
R = Path("/run/shio-m17")
C = R / "capture"
LOG = C / "denial-private.log"
PROTOCOL = "2025-11-25"
MCP_TOOLS = {"shio_system_summary","shio_service_status","shio_desktop_evidence"}


def ensure_gbm_gate(o):
    k = o.get("kernel_sync_file", {})
    require(o.get("udmabuf", {}).get("open") == "okay" and o.get("native_extension") is True
            and NATIVE in o.get("egl_display_extensions", ())
            and o.get("native_sync_created") is True and o.get("rendered") is True
            and o.get("egl_platform") == "GBM/0x31d7"
            and o.get("egl_display_driver") == "kms_swrast"
            and o.get("gbm_backend") == "drm" and o.get("drm_node") == "/dev/dri/card0"
            and o.get("drm_fd_route") == "existing-seatd-lease"
            and o.get("drm_kernel_driver") == "virtio_gpu" and o.get("drm_transport") == "virtio-pci"
            and str(o.get("renderer", "")).startswith("llvmpipe")
            and str(o.get("gles_version", "")).endswith("Mesa 26.3.1") and
            k.get("status_final") == 1 and k.get("fences_final", 0) >= 1 and k.get("pollin") is True,
            "no stock EGL native sync_file: refuse to infer functional desktop")


def mcp(path):
    p = Path(path)
    require(re.fullmatch(r"/nix/store/[a-z0-9]{32}-shioctl-0\.2\.0/bin/shioctl", str(p)) is not None,
            "wrong MCP package")
    require(p.resolve(strict=True)==Path("/run/current-system/sw/bin/shioctl").resolve(strict=True),
            "MCP is not the installed entry for the booted ShioOS generation")
    reqs = [
        {"method":"initialize","id":1,"params":{"protocolVersion":PROTOCOL,"capabilities":{},
             "clientInfo":{"name":"shio-m17-guest-verification","version":"1"}}},
        {"method":"notifications/initialized"}, {"method":"tools/list","id":2},
        {"method":"tools/call","id":3,"params":{"name":"shio_system_summary"}},
        {"method":"tools/call","id":4,"params":{"name":"shio_desktop_evidence"}},
        {"method":"tools/call","id":5,"params":{"name":"shio_service_status","arguments":{"role":"system"}}},
    ]
    inp = "".join(json.dumps(dict(r,jsonrpc="2.0"))+"\n" for r in reqs)
    proc = subprocess.run([str(p),"mcp"],text=True,input=inp,capture_output=True,check=True,timeout=27)
    require(not proc.stderr and len(proc.stdout)<32768, "unexpected MCP stream")
    messages = [json.loads(r) for r in proc.stdout.splitlines()]
    require([m["id"] for m in messages]==[1,2,3,4,5], "unexpected MCP ordering")
    require(messages[0]["result"]["protocolVersion"]==PROTOCOL, "MCP handshake failed")
    tools = messages[1]["result"]["tools"]
    require(len(tools)==3 and {x["name"] for x in tools}==MCP_TOOLS and
            all(t["annotations"]["readOnlyHint"] is True and t["annotations"]["destructiveHint"] is False for t in tools), "unexpected MCP capability")
    values = []
    for m in messages[2:]:
        val = m["result"]
        d = val["structuredContent"]
        require(not val["isError"] and json.loads(val["content"][0]["text"])==d,"MCP semantic mismatch")
        values.append(d)
    system, desk, role = values
    require(system["architecture"]=="aarch64" and system["kernel_version"]=="6.18.68"
            and system["os"]["id"]=="nixos" and desk["drm_connectors"]["connected"]==1
            and desk["proves_rendering_or_touch"] is False and role["unit"]=="multi-user.target"
            and role["active"]=="active" and role["load"]=="loaded","wrong live guest in MCP results")


def read_log(max_bytes=5 * 1024 * 1024):
    with open(LOG,"rb") as f:
        data = f.read(max_bytes+1)
    require(len(data)<=max_bytes,"renderer log exceeded scope")
    return data.rpartition(b"\n")[0].decode("utf-8",errors="replace")


def real_kms(stats):
    ready = ("ready_with_fence","fence_signals","real_submissions","physical_presentations")
    count = {k:int(stats.get(k,0)) for k in (*ready,"estimated_presentations")}
    return count if all(count[k]>0 for k in ready) and count["estimated_presentations"]==0 else None


def write_marker(name):
    p = C / (name+".pending")
    p.write_text("good\n")
    p.replace(C / name)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--gate-record":
        # Exact same comparator, replaying evidence only. Not a new VM run.
        q = Path(sys.argv[2])
        require(q.is_file() and q.stat().st_size <= 256*1024, "not bounded proof JSON")
        record = json.loads(q.read_text())
        matches = [o for o in record.get("measurements",[]) if o.get("phase")=="desktop"]
        require(len(matches)==1, "not one positive EGL phase")
        ensure_gbm_gate(matches[0])
        print("M15_OFFLINE_GATE_REPLAY=verified-record-only",flush=True)
        return
    prefix, line = (C/"egl").read_text().rstrip("\n").split("=",1)
    require(prefix=="M15_EGL", "missing ordinary-user EGL evidence")
    ensure_gbm_gate(json.loads(line))
    if sys.argv[1:]==["--gate-egl"]:
        return
    require(not sys.argv[1:], "unknown desktop verifier mode")
    receipt = guest_identity(seat_gid=fixture_seat_group())
    require(receipt["seat"].get("Active")=="yes" and receipt["seat"].get("Seat")=="seat0",
            "not the expected unprivileged local seat")
    observe=runpy.run_path(str(B/"fixed_wayland.py"))["observe"]
    summarize=runpy.run_path(str(B/"fixed_render_stats.py"))["summarize"]
    launcher=Path((R/"launcher").read_text().strip())
    ctl=launcher.with_name("denialctl")
    runtime=Path(os.environ["XDG_RUNTIME_DIR"])
    until=time.monotonic()+282
    start=None
    why="no compositor"
    while time.monotonic()<until and start is None:
        for p in sorted(runtime.glob("wayland-*")):
            if not re.fullmatch(r"wayland-[0-9]{1,4}",p.name):
                continue
            try:
                token, delivery=observe(p,15008,ctl)
                data=read_log()
                counters=real_kms(summarize(data))
                require(counters is not None,"waiting for native-fenced real KMS presentation")
                start=(p, token, counters, delivery)
                break
            except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as e:
                why=type(e).__name__+": "+str(e).splitlines()[0][:110]
        if start is None: time.sleep(3)
    require(start is not None, "no real desktop: "+why)
    p, token, counters, delivery = start
    entry=json.loads(Path("/etc/shio/mcp.json").read_text())["mcpServers"]["shio"]
    require(entry.get("args")==["mcp"],"wrong MCP entry")
    mcp(entry["command"])
    start_time=time.monotonic()
    write_marker("start")
    # Preserve the same compositor peer/generation for over a minute. These
    # are observations, not commands to modify the desktop or its time.
    for _ in range(10):
        time.sleep(8.5)
        nxt,_=observe(p,15008,ctl)
        require(nxt==token,"compositor/Flutter mode changed during graphic capture")
    data=read_log()
    audit=real_kms(summarize(data))
    require(audit is not None and audit["physical_presentations"]>counters["physical_presentations"],
            "fenced KMS frames did not continue")
    process_pid,_,_=token[0]
    nodes=set()
    try:
        visible_fds=list(Path(f"/proc/{process_pid}/fd").iterdir())[:4096]
    except (PermissionError, FileNotFoundError):
        visible_fds=[]
    for item in visible_fds:
        try:
            dest=os.readlink(item)
            if re.fullmatch(r"/dev/dri/(card|renderD)[0-9]+",dest): nodes.add(dest)
            if dest=="/dev/udmabuf": nodes.add(dest)
        except (FileNotFoundError,PermissionError):
            pass
    display_nodes=sorted(set(re.findall(r"verified scene EGL device identity[^\n]*?node=(/dev/dri/renderD[0-9]+)",data)))
    native_fatal = "failed to export the output ready native fence" in data or "EGL_ANDROID_native_fence_sync]" in data
    require(not native_fatal,"native-fence failure still observed")
    result={"ordinary_identity":receipt,"same_compositor_peer":True,
            "stable_seconds":round(time.monotonic()-start_time,3),
            "globals":sorted(token[1]),"flutter_generation":token[2],"mode":token[3],
            "mcp_protocol":PROTOCOL,"mcp_calls":3,
            "kmsg_virtual_scanout":audit,"kmsg_start":counters,
            "denial_verified_egl_render_nodes":display_nodes,"denial_observed_open_nodes":sorted(nodes),
            "is_hardware_or_board_test":False}
    print("M15_DESKTOP=" + json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
    write_marker("finish")


if __name__=="__main__":
    main()
