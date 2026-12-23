"""Read-only Wayland, Denial and MCP proof from one ordinary guest session."""
import json
import os
from pathlib import Path
import platform
import re
import socket
import stat
import struct
import subprocess
import time

RUN = Path("/run/shio-m6")
UID = 15008
REQUIRED = frozenset(("wl_compositor","wl_output","wl_shm","xdg_wm_base"))
MCP_TOOLS = frozenset(("shio_system_summary","shio_service_status","shio_desktop_evidence"))
PROTOCOL = "2025-11-25"
MIN_STABLE = 6.0


def need(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def command(args, *, env=None, timeout=18):
    p=subprocess.run(args,text=True,capture_output=True,check=True,timeout=timeout,env=env)
    return p.stdout


def registry(path, uid):
    """Require authentic peer credentials and completion of Wayland display.sync."""
    meta=path.stat(follow_symlinks=False)
    need(stat.S_ISSOCK(meta.st_mode) and meta.st_uid==uid, "not the user's Wayland socket")
    until=time.monotonic()+4.5
    elements=set()
    buf=b""
    received=0
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(max(.05,until-time.monotonic()))
        s.connect(str(path))
        pid,own_uid,_=struct.unpack("=3i",s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        need(pid>1 and own_uid==uid,"Wayland peer is not the ordinary test user")
        need(Path(f"/proc/{pid}/comm").read_text().strip()=="deniald","Wayland peer is not Denial")
        s.sendall(struct.pack("=IIIIII",1,(12<<16)|1,2,1,12<<16,3))
        while received<=131072 and time.monotonic()<until:
            s.settimeout(max(.05,until-time.monotonic()))
            chunk=s.recv(16384)
            need(bool(chunk),"Wayland disconnected before registry sync")
            received+=len(chunk)
            buf+=chunk
            while len(buf)>=8:
                obj,word=struct.unpack_from("=II",buf)
                size,op=word>>16,word&65535
                need(8<=size<=65532 and not size%4,"invalid Wayland frame")
                if len(buf)<size:
                    break
                body,buf=buf[8:size],buf[size:]
                if obj==2 and op==0 and len(body)>=12:
                    _,n=struct.unpack_from("=II",body)
                    if 0<n<=128 and 8+n<=len(body) and body[7+n]==0:
                        elements.add(body[8:7+n].decode("ascii"))
                elif obj==3 and op==0:
                    need(REQUIRED<=elements,"required Wayland globals are missing")
                    return (pid,meta.st_dev,meta.st_ino),elements
    raise RuntimeError("Wayland registry exceeded its time or data limit")


def delivery_summary(ui):
    trace = ui.get('output_frame_delivery')
    if not isinstance(trace, dict) or trace.get('enabled') is not True:
        return {'enabled': False}
    result = {'enabled': True}
    for key in ('total_published', 'evicted_terminal_records'):
        if type(trace.get(key)) is int:
            result[key] = trace[key]
    for key, value in zip(trace.get('outcomes', []), trace.get('total_outcomes', [])):
        if key in ('presented', 'elapsed_successor', 'power_off', 'unpowered_output',
                   'invalid_wake_or_fingerprint') and type(value) is int:
            result[key] = value
    result['pending_count'] = len(trace.get('pending', []))
    return result


def observe(path, uid, ctl):
    token, names=registry(path,uid)
    env=dict(os.environ,WAYLAND_DISPLAY=path.name)
    status=json.loads(command([ctl,"--json","status"],env=env,timeout=12))
    outputs=[o for o in status["outputs"]["outputs"]
             if all(o.get(k) is True for k in ("enabled","connected","powered"))]
    need(len(outputs)==1,"expected one connected powered Denial output")
    ui=status["ui"]
    need(ui.get("active_mode")=="official_optimized" and ui.get("error")=="" and
         type(ui.get("generation")) is int and ui["generation"]>0,"official Flutter runtime is not live")
    m=outputs[0]["current_mode"]
    size=(m["width"],m["height"])
    need(all(type(x) is int and 128<=x<=4096 for x in size),"unusable active output mode")
    if 'output_frame_delivery' not in ui:
        detail = json.loads(command([ctl,'--json','ui','status'],env=env,timeout=12))
        ui = detail.get('ui',detail)
    return (token, frozenset(names)&REQUIRED, status['ui']['generation'], size), delivery_summary(ui)


def mcp(entry):
    need(set(entry)=={"command","args"} and entry["args"]==["mcp"],"unexpected module configuration")
    p=Path(entry["command"])
    need(re.fullmatch(r"/nix/store/[a-z0-9]{32}-shioctl-0\.2\.0/bin/shioctl",str(p)) is not None
         and p.resolve(strict=True)==Path("/run/current-system/sw/bin/shioctl").resolve(strict=True),
         "MCP is not the installed M4 package")
    q=[
       {"method":"initialize","id":1,"params":{"protocolVersion":PROTOCOL,"capabilities":{},
                 "clientInfo":{"name":"m6-guest","version":"1"}}},
       {"method":"notifications/initialized"}, {"method":"tools/list","id":2},
       {"method":"tools/call","id":3,"params":{"name":"shio_system_summary"}},
       {"method":"tools/call","id":4,"params":{"name":"shio_desktop_evidence"}},
       {"method":"tools/call","id":5,"params":{"name":"shio_service_status",
                                             "arguments":{"role":"system"}}},
    ]
    lines="".join(json.dumps(dict(r,jsonrpc="2.0"))+"\n" for r in q)
    proc=subprocess.run([str(p),*entry["args"]],input=lines,text=True,capture_output=True,timeout=28,check=True)
    need(not proc.stderr and len(proc.stdout)<32768,"invalid MCP stream")
    msgs=[json.loads(l) for l in proc.stdout.splitlines()]
    need([m["id"] for m in msgs]==[1,2,3,4,5],"missing MCP response")
    need(msgs[0]["result"]["protocolVersion"]==PROTOCOL,"wrong MCP protocol")
    t=msgs[1]["result"]["tools"]
    need(len(t)==3 and {x["name"] for x in t}==MCP_TOOLS and
         all(x["annotations"]["readOnlyHint"] is True for x in t),"MCP exposed unrequested tools")
    results=[]
    for m in msgs[2:]:
        val=m["result"]
        data=val["structuredContent"]
        need(val["isError"] is False and json.loads(val["content"][0]["text"])==data,"MCP payload mismatch")
        results.append(data)
    return tuple(results)


def main():
    uid=os.getuid()
    gid=int((RUN/"seat-gid").read_text().strip())
    need(uid==os.geteuid()==UID and os.getgid()==os.getegid()==UID and
         gid!=UID and set(os.getgroups()) in ({gid},{UID,gid}),"unexpected identity or supplemental access")
    status=Path("/proc/self/status").read_text()
    fields=dict(line.split(":\t",1) for line in status.splitlines() if ":\t" in line)
    need(all(int(fields[c],16)==0 for c in ("CapEff","CapPrm","CapBnd","CapAmb","CapInh"))
         and fields["NoNewPrivs"]=="1","process has access beyond the seat group")
    need(Path("/proc/1/comm").read_text().strip()=="systemd" and platform.machine()=="aarch64",
         "not the ARM64 guest system")
    runtime=Path(os.environ["XDG_RUNTIME_DIR"])
    need(str(runtime)==f"/run/user/{uid}" and runtime.stat().st_uid==uid,"not this user's PAM runtime")
    sid=os.environ["XDG_SESSION_ID"]
    need(re.fullmatch(r"[A-Za-z0-9_]{1,32}",sid),"invalid PAM session ID")
    login=command(["/run/current-system/sw/bin/loginctl","show-session",sid,
                   "-p","User","-p","Active","-p","Seat","-p","VTNr","-p","Type"],timeout=10)
    attrs=dict(x.split("=",1) for x in login.splitlines() if "=" in x)
    need(attrs.get("User")==str(uid) and attrs.get("Active")=="yes" and
         attrs.get("Seat")=="seat0" and attrs.get("VTNr")=="1" and attrs.get("Type") in {"tty","wayland"},
         "no active local PAM seat and virtual console for the test user")
    launcher=Path((RUN/"launcher").read_text().strip())
    ctl=launcher.with_name("denialctl")
    route=Path("/mnt/shio-m6/render-route").read_text().strip()
    need(route in {"software-default","software-offscreen","software-single","software-locked",
                   "software-trace","software-m9","software-m10","software-m10-softpipe","software-m11"},"unknown fixture renderer route")
    path=None
    until=time.monotonic()+(145 if route in {"software-m9","software-m10","software-m10-softpipe","software-m11"} else 82)
    last="no Wayland socket"
    while time.monotonic()<until and path is None:
        for p in sorted(runtime.glob("wayland-*"))[:16]:
            if not re.fullmatch(r"wayland-[0-9]{1,4}",p.name):
                continue
            try:
                first,early=observe(p,uid,ctl)
                path=p
                break
            except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as error:
                last=type(error).__name__+": "+str(error)[:110]
        if path is None:
            time.sleep(.5)
    need(path is not None,"Denial did not become live: "+last)

    start=time.monotonic()
    summary,desktop,system=mcp(json.loads(Path("/etc/shio/mcp.json").read_text())["mcpServers"]["shio"])
    need(summary["os"]["id"]=="nixos" and summary["architecture"]=="aarch64" and
         summary["kernel_version"]=="6.18.68","MCP did not read this guest")
    need(desktop["proves_rendering_or_touch"] is False and
         desktop["display_manager"]["load"]=="not-found","wrong display policy evidence")
    drm=desktop["drm_connectors"]
    need(drm["probe"]=="observed" and type(drm["connected"]) is int and drm["connected"]>=1,
         "MCP did not observe connected DRM")
    need(system["unit"]=="multi-user.target" and system["load"]=="loaded" and
         system["active"]=="active","MCP did not read active multi-user")
    time.sleep(max(0,MIN_STABLE-(time.monotonic()-start)))
    second,late=observe(path,uid,ctl)
    need(second==first,"Wayland peer, UI generation or mode did not remain stable")
    elapsed=round(time.monotonic()-start,3)
    proof={"stage":"actual-patched-ext4-stage2","pid1":"systemd","uid":uid,
           "cap_eff":"0","cap_prm":"0","cap_bnd":"0","no_new_privs":True,"extra_seat_group_only":True,
           "login_type":attrs["Type"],"active_seat":True,"same_compositor_peer":True,
           "wayland_globals":sorted(second[1]),"denial_active_outputs":1,
           "denial_ui_mode":"official_optimized","denial_ui_generation":second[2],
           "mode_width":second[3][0],"mode_height":second[3][1],
           "stable_seconds":elapsed,"os":summary["os"],"arch":summary["architecture"],
           "kernel":summary["kernel_version"],"connected_drm":drm["connected"],
           "mcp_protocol":PROTOCOL,"mcp_tool_calls":3,"tablet_verified":False}
    proof["software_renderer_route"]=route
    proof["delivery_snapshots"]=[early,late]
    dest=runtime/"shio-m6-proof.json"
    temp=dest.with_suffix(".partial")
    with temp.open("x") as f:
        f.write(json.dumps(proof,separators=(",",":"),sort_keys=True)+"\n")
    temp.replace(dest)


if __name__=="__main__":
    main()
