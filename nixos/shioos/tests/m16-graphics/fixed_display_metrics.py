"""Boot the declared ARM64 stage-2 filesystem; verify real desktop and MCP proof."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import os
import select
import subprocess
import sys
import tempfile
import time

from scanout_control import collect as collect_control, markers as control_markers

KERNEL_SHA = "ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
LIMIT = 4 * 1024 * 1024
PHASES = ("POLICY_OK","profile","GRAPHICS","session","EVIDENCE","CAPTURE","RETURN")
DIAGNOSTIC_ROUTES = {"software-m9","software-m10","software-m10-softpipe","software-m11"}
M10_ROUTES = DIAGNOSTIC_ROUTES - {"software-m9"}
GLOBAL_NAMES = ["wl_compositor","wl_output","wl_shm","xdg_wm_base"]


def hash_of(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(2**20),b""):
            h.update(b)
    return h.hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def decode(s):
    obj=json.loads(s)
    expect={
        "stage":"actual-patched-ext4-stage2","pid1":"systemd","uid":15008,
        "cap_eff":"0","cap_prm":"0","cap_bnd":"0","no_new_privs":True,
        "extra_seat_group_only":True,"active_seat":True,"same_compositor_peer":True,
        "wayland_globals":GLOBAL_NAMES,"denial_active_outputs":1,
        "denial_ui_mode":"official_optimized","arch":"aarch64","kernel":"6.18.68",
        "mcp_protocol":"2025-11-25","mcp_tool_calls":3,"tablet_verified":False,
    }
    need(isinstance(obj,dict) and all(type(obj.get(k)) is type(v) and obj[k]==v
         for k,v in expect.items()),"unqualified graphics/MCP guest proof")
    need(isinstance(obj.get("os"),dict) and obj["os"].get("id")=="nixos","not the NixOS guest")
    need(obj.get("login_type") in {"tty","wayland"},"not a local PAM session")
    need(type(obj.get("denial_ui_generation")) is int and obj["denial_ui_generation"]>0,
         "Flutter runtime did not stay active")
    need(type(obj.get("connected_drm")) is int and obj["connected_drm"]>=1,"no DRM display observed")
    need(type(obj.get("stable_seconds")) in (int,float) and 6<=obj["stable_seconds"]<=75,
         "observation too short or invalid")
    for field in ("mode_width","mode_height"):
        need(type(obj.get(field)) is int and 128<=obj[field]<=4096,"invalid active display dimensions")
    return obj


def gles_control_evidence(serial):
    """A valid two-color FBO control != desktop, even with matched draw shape."""
    need("SHIO_M6_POLICY_OK=1" in serial and "SHIO_M6_RETURN=0" in serial and
         "SHIO_M6_EVIDENCE=" not in serial and "SHIO_M6_ERROR=" not in serial and
         "M10_CONTROL_POLICY=uid15008-no-caps-measured" in serial,
         "invalid GLES control-only guest proof")
    shas=re.findall(r'M10_CONTROL_SHA256=([0-9a-f]{64})(?:\r?\n)',serial)
    need(len(shas)==1, "missing GLES control identity")
    all_routes={}
    for route in ("gbm","surfaceless"):
        prefix="M10_CONTROL route="+route+" status="
        lines=re.findall(re.escape(prefix)+r'([^\r\n]{1,700})',serial)
        statuses=[x.split(" ",1)[0] for x in lines]
        exits=re.findall(r'M10_CONTROL_EXIT='+route+r':(\d{1,3})(?:\r?\n)',serial)
        need(len(exits)==1,"incomplete GLES control subcase")
        rc=int(exits[0])
        item={"return":rc,"markers":lines,"two_synthetic_colors_verified":False}
        if rc==0:
            need(statuses==["context","enter","pixel","enter","pixel","success"] and
                 "uid=15008" in lines[0] and "renderer=" in lines[0] and
                 lines[2].startswith("pixel pass=1 rgb=201,35,19 ") and
                 lines[4].startswith("pixel pass=2 rgb=37,217,79 "), "invalid synthetic color readback")
            item["two_synthetic_colors_verified"]=True
        else:
            need("success" not in statuses,"contradictory control result")
        all_routes[route]=item
    need(any(x["two_synthetic_colors_verified"] for x in all_routes.values()), "no valid GLES control")
    return {"stage":"independent synthetic EGL/GLES offscreen draw, no compositor",
            "binary_sha256":shas[0],"routes":all_routes,"desktop_verified":False,
            "virtual_scanout_verified":False,"hardware_verified":False,"denial_launched":False}

def extract(text, final=True):
    order=[]
    result=None
    exact={"POLICY_OK":"1","GRAPHICS":"virtio-and-declarative-mesa","CAPTURE":"window","RETURN":"0"}
    for l in text.splitlines():
        m=re.search(r"(?:^|\s)SHIO_M6_(POLICY_OK|STAGE|GRAPHICS|EVIDENCE|CAPTURE|RETURN|ERROR)=(.*)$",l)
        if not m:
            continue
        name,tail=m.groups()
        if name=="ERROR":
            raise ValueError("guest check failed: "+tail[:160])
        if name=="STAGE":
            need(tail in {"stage2-profile","pam-session"},"unexpected guest stage")
            name={"stage2-profile":"profile","pam-session":"session"}[tail]
        if name in exact:
            need(tail==exact[name],"incorrect "+name)
        need(len(order)<len(PHASES) and PHASES[len(order)]==name,"unexpected guest marker order")
        order.append(name)
        if name=="EVIDENCE":
            result=decode(tail)
    if final:
        need(tuple(order)==PHASES,"guest proof and clean return were not complete")
    elif "CAPTURE" not in order:
        return None
    return result


class BlankScanout(ValueError):
    def __init__(self, details):
        super().__init__("no nontrivial desktop pixels in the active scanout")
        self.details=details


def ppm_metrics(frame, wanted):
    need(len(frame)<=52*1024*1024,"scanout dump exceeds safety bound")
    m=re.match(rb"^P6[ \t\r\n]+([0-9]{1,4})[ \t]+([0-9]{1,4})[ \t\r\n]+255(?:\r\n|\n)",frame)
    need(m,"not a supported QEMU RGB scanout")
    w,h=int(m[1]),int(m[2])
    need((w,h)==wanted,"scanout size does not match the active Denial mode")
    data=memoryview(frame)[m.end():]
    need(len(data)==w*h*3,"truncated scanout")
    palette=set()
    lit=0
    count=0
    for i in range(0,len(data),21):
        r,g,b=data[i:i+3]
        palette.add((r//16,g//16,b//16))
        if max(r,g,b)>=16:
            lit+=1
        count+=1
    fraction=lit/count
    metrics={"width":w,"height":h,"quantized_colors":len(palette),
             "capture_sha256":hashlib.sha256(frame).hexdigest(),
             "all_rgb_bytes_zero":not any(data),
             "lit_sample_percent":round(fraction*100,2)}
    if fraction<.15 or len(palette)<5:
        raise BlankScanout(metrics)
    return metrics


# Actual Denial v0.7.6's default black desktop is intentionally sparse.
# Fixed regions in the verified 1280x800 route: top workspace row, time
# glyphs, and calendar/date line. No threshold change for other outputs.
SHELL_REGIONS = {"workspaces":(580,0,700,34), "clock":(85,85,390,180), "date":(85,183,420,225)}
PANEL_REGIONS = {"workspaces":(580,0,700,34), "clock":(1217,3,1268,30), "date":(1141,3,1212,30)}

def shell_clock_frame(data, full_metrics):
    if (full_metrics["width"],full_metrics["height"])!=(1280,800):
        return None
    # ppm_metrics has already checked dimensions and payload length.
    body=memoryview(data)[len(data)-1280*800*3:]
    full=full_metrics["lit_sample_percent"]>=15 and full_metrics["quantized_colors"]>=5
    record={"variant":"full-panel-clock" if full else "sparse-desktop-clock"}
    masks={}
    for name,(x0,y0,x1,y1) in (PANEL_REGIONS if full else SHELL_REGIONS).items():
        mask=bytearray()
        palette=set()
        for y in range(y0,y1):
            for x in range(x0,x1):
                i=(y*1280+x)*3
                r,g,b=body[i:i+3]
                mask.append(max(r,g,b)>=80)
                if max(r,g,b)>=32:
                    palette.add((r//16,g//16,b//16))
        record[name]={"lit_pixels":sum(mask),"colors":len(palette),
                      "mask_sha256":hashlib.sha256(mask).hexdigest()}
        masks[name]=mask
    valid=(60<=record["workspaces"]["lit_pixels"]<=800
           and all(record[k]["colors"]>=5 for k in masks))
    if full:
        valid&=(30<=record["clock"]["lit_pixels"]<=450 and 20<=record["date"]["lit_pixels"]<=550)
    else:
        valid&=(950<=record["clock"]["lit_pixels"]<=8500 and 200<=record["date"]["lit_pixels"]<=2200)
    return record,masks,valid

def clock_update_pair(a,b):
    summary_a,ma,valid_a=a
    summary_b,mb,valid_b=b
    if not (valid_a and valid_b) or summary_a.get("variant")!=summary_b.get("variant") or any(
            summary_a[k]["mask_sha256"]!=summary_b[k]["mask_sha256"] for k in ("workspaces","date")):
        return None
    delta=sum(x!=y for x,y in zip(ma["clock"],mb["clock"]))
    union=sum(x or y for x,y in zip(ma["clock"],mb["clock"]))
    minimum=8 if summary_a.get("variant")=="full-panel-clock" else 180
    if delta<minimum or delta>.78*union:
        return None
    return delta

class StdioMonitor:
    """QEMU's standard local QMP pipe. No host listening socket is necessary."""
    def __init__(self,proc):
        self.proc=proc
        self.buffer=b""
        self.next_id=0
        need("QMP" in self.receive(10),"QEMU monitor did not greet")
        self.request("qmp_capabilities")

    def receive(self, seconds):
        until=time.monotonic()+seconds
        fd=self.proc.stdout.fileno()
        while b"\n" not in self.buffer:
            remain=until-time.monotonic()
            need(remain>0 and select.select([fd],[],[],remain)[0],"QEMU monitor did not reply")
            block=os.read(fd,16384)
            need(block,"QEMU monitor disconnected")
            self.buffer+=block
            need(len(self.buffer)<=131072,"unexpectedly large QEMU monitor response")
        line,self.buffer=self.buffer.split(b"\n",1)
        return json.loads(line)

    def request(self,name,args=None):
        need(name in {"qmp_capabilities","screendump"},"not a permitted fixture query")
        self.next_id+=1
        id_=self.next_id
        req={"execute":name,"id":id_}
        if args is not None:
            req["arguments"]=args
        self.proc.stdin.write((json.dumps(req)+"\n").encode("ascii")); self.proc.stdin.flush()
        for _ in range(32):
            response=self.receive(6)
            if response.get("id")==id_:
                need("return" in response,"QEMU refused the read-only scanout")
                return
        raise ValueError("missing QEMU monitor response")

    def dump(self,dest):
        self.request("screendump",{"filename":str(dest)})

def pathval(p):
    p=p.resolve(strict=True)
    need(p.is_file(),"fixture input must be a regular file")
    return str(p).replace(",",",,")


def log_text(path):
    with path.open("rb") as f:
        data=f.read(LIMIT+1)
    need(len(data)<=LIMIT,"guest serial log exceeded safety bound")
    return data.decode("utf8",errors="replace")


def m11_board_probe(serial):
    marks=[json.loads(v) for v in re.findall(r'M11_BOARD_MODULES=(\{[^\r\n]{1,2048}\})',serial)]
    expect={"active_kernel":"6.18.68","data_kernel":"7.4.0-ylp-preview",
        "no_board_named_modules_loaded":True,"active_board_tree_absent":True,
        "uid":15008,"cap_eff":0,"cap_prm":0,"cap_bnd":0,"no_new_privs":True,
        "lock_sha256":"705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f"}
    need(len(marks)==2 and "M11_BOARD_CHECK_FAILED=" not in serial,"invalid module checkpoints")
    pre,post=marks
    for proof,phase,n in ((pre,"pre",36),(post,"post",0)):
        expected=dict(expect,phase=phase,inventory_verified=n,lookups=n)
        need(set(proof)==set(expected) and all(type(proof[k]) is type(v) and proof[k]==v
             for k,v in expected.items()),"module checkpoint, identity, or count mismatch")
    need(serial.index("M11_BOARD_MODULES=")<serial.index("SHIO_M6_CAPTURE=window")<
         serial.rindex("M11_BOARD_MODULES=")<serial.index("SHIO_M6_RETURN=0"),"module checkpoints out of order")
    return {"module_checkpoints":marks,"verification_phase":"same exact generic guest, before and after desktop",
            "hardware_verified":False,"board_kernel_booted":False}


def m11_native_display(serial):
    """Independent native KMS proof, not a guess about missing per-call booleans."""
    begin=serial.index("SHIO_M6_CAPTURE=window")
    end=serial.index("SHIO_M6_RETURN=0")
    window=serial[begin:end]
    fields=("ready_published","ready_with_fence","fence_signals",
            "real_submissions","presentations","physical_presentations","estimated_presentations")
    valid=[]
    for raw in re.findall(r'M7_STATS=(\{[^\r\n]{1,4096}\})',window):
        t=json.loads(raw)
        if t.get("truncated") is not False or not all(
                type(t.get(k)) is int and 0<=t[k]<2**31 for k in fields):
            continue
        c={k:t[k] for k in fields}
        k=c["physical_presentations"]
        if 0<k<=min(c["ready_published"],c["ready_with_fence"],c["fence_signals"],
                    c["real_submissions"],c["presentations"]) and c["estimated_presentations"]==0:
            valid.append(c)
    observed=[]
    for raw in re.findall(r'M9_STATS=(\{[^\r\n]{1,8192}\})',window):
        p=json.loads(raw)
        if p.get("loss_free") is not True or not isinstance(p.get("counts"),dict):
            continue
        have=p["counts"]
        observed.extend(k for k in ("ffi.present_gl","ffi.present_view") if all(
            type(have.get(k+"."+phase)) is int and have[k+"."+phase]>0 for phase in ("enter","return")))
    need(bool(valid) and set(observed)=={"ffi.present_gl","ffi.present_view"},
         "missing positively observed native callback returns and virtual KMS presentation")
    return dict(virtual_kms_audit_max=max(valid,key=lambda e:e["physical_presentations"]),
                present_callbacks_observed_enter_and_return=sorted(set(observed)),
                semantics="DRM KMS events in the generic QEMU guest; not tablet or host display",
                sampling="maximum verified cumulative snapshot; snapshots are never summed")


def m10_capture_phase(serial):
    bounded = serial[-262144:]
    m10=[json.loads(s) for s in re.findall(r'M10_LIVE=(\{[^\r\n]{1,2048}\})',bounded)]
    returns={r.get("seq") for r in m10 if r.get("point")=="return"}
    first = next((d for d in m10 if d.get("point")=="draw" and
                  d.get("proof")=="own-launcher-child"),None)
    if first and first.get("seq") in returns:
        return "after-first-indexed-draw-return-observed"
    return "before-first-indexed-draw-return-observed"

def capture_status(path):
    # Incomplete final serial line may appear while QEMU is still writing.
    serial=log_text(path)
    cut=max(serial.rfind("\n"),serial.rfind("\r"))
    return extract(serial[:cut] if cut>=0 else "",final=False)


def run(a, *, standard_boot=None):
    need(30<=a.timeout<=(570 if standard_boot else 420),"outside the bounded VM test window")
    if standard_boot is not None:
        standard_boot.validate(a)
    need(len({p.resolve() for p in (a.kernel,a.rootfs,a.payload,a.serial,a.evidence)})==5,
         "fixture input and output paths overlap")
    for p in (a.kernel,a.rootfs,a.payload):
        pathval(p)
    need(not any(p.exists() or p.is_symlink() for p in (a.serial,a.evidence)),
         "output paths must not exist")
    need(hash_of(a.kernel)==KERNEL_SHA,"unexpected generic ARM64 kernel")
    root_digest=hash_of(a.rootfs)
    now=time.monotonic()
    end=now+a.timeout
    with tempfile.TemporaryDirectory(prefix="shio-m6-") as tmp:
        private=Path(tmp)
        append=" ".join((
          "root=/dev/vda","rootwait","rootfstype=ext4","rw","init=/init","console=ttyAMA0,115200n8",
          "systemd.show_status=1","systemd.unit=kernel-command-line.target",
          "systemd.mask=serial-getty@ttyAMA0.service","systemd.mask=getty@tty1.service",
          "systemd.run_success_action=poweroff","systemd.run_failure_action=poweroff",
          "systemd.journald.forward_to_console=1",
          "systemd.mount-extra=/dev/vdb:/mnt/shio-m6:ext4:ro,nosuid,nodev",
          "systemd.run=/mnt/shio-m6/guest-bootstrap.sh",
        ))
        if a.m10_early: append += ' shio_m10_early=1'
        if a.m10_profile: append += ' shio_m10_profile=1'
        if a.m10_shell_clock: append += ' shio_m10_shell_clock=1'
        gpu = 'virtio-gpu-pci'
        if a.compact:
            gpu += ',xres=800,yres=600'
            append += ' video=Virtual-1:800x600@60'
        cmd=[str(a.qemu.resolve(strict=True)), "-no-user-config","-nodefaults","-machine","virt","-accel","tcg",
             "-cpu","max","-smp",str(a.vcpus),"-m","3584","-display","none","-monitor","none",
             "-chardev","file,id=serialout,path="+str(a.serial.resolve()).replace(",",",,"),
             "-serial","chardev:serialout","-nic","none","-no-reboot","-qmp","stdio",
             *([] if standard_boot else ["-kernel",str(a.kernel.resolve()),"-append",append]),
             "-drive","if=none,format=raw,snapshot=on,id=root,file="+pathval(a.rootfs),
             "-device","virtio-blk-pci,drive=root",
             "-drive","if=none,format=raw,readonly=on,id=sidecar,file="+pathval(a.payload),
             "-device","virtio-blk-pci,drive=sidecar","-device",gpu,
             "-device","qemu-xhci","-device","usb-tablet"]
        if standard_boot is not None:
            # Keep root and accessory as vda/vdb: enumerate the virtual ESP last.
            cmd.extend(standard_boot.qemu_args(a.kernel))
        for p in a.qemu_data_dir:
            cmd.extend(("-L",str(p.resolve(strict=True))))
        frames=[]
        observations=[]
        errfile=a.serial.with_name(a.serial.name+".qemu-stderr.log")
        need(errfile.resolve() not in {p.resolve() for p in (a.rootfs,a.payload,a.kernel,a.serial,a.evidence)},
             "QEMU stderr path overlaps a fixture input or output")
        with a.serial.open("xb"):
            pass
        with errfile.open("xb") as err:
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
            try:
                monitor=StdioMonitor(proc)
                if a.gles_control:
                    need(proc.wait(timeout=max(.1,end-time.monotonic()))==0,
                         "QEMU GLES control did not power off cleanly")
                elif a.console_control:
                    observations=collect_control(lambda: log_text(a.serial), monitor, private, proc, end)
                    need(proc.wait(timeout=max(.1,end-time.monotonic()))==0,
                         "QEMU control did not power off cleanly")
                else:
                    proof=None
                    while time.monotonic()<end:
                        proof=capture_status(a.serial)
                        if proof is not None:
                            break
                        if proc.poll() is not None:
                            raise ValueError("QEMU exited before the scanout invitation")
                        time.sleep(.35)
                    need(proof is not None and proc.poll() is None,"guest desktop observation timed out")
                    if a.keep_scanout is not None:
                        a.keep_scanout.mkdir(mode=0o700,exist_ok=False)
                    capture_started=time.monotonic()
                    m10_route=proof.get("software_renderer_route") in M10_ROUTES
                    if a.m10_shell_clock:
                        need(m10_route and not a.m10_early,"specific Denial clock proof requires an extended diagnostic route")
                    limit=46 if a.m10_shell_clock else 23 if m10_route and not a.m10_early else 8
                    clock_refs={}
                    for i in range(1,limit+1):
                        if proc.poll() is not None:
                            break
                        point={}
                        if m10_route:
                            intervals=log_text(a.serial)
                            if "M6_SESSION_END " in intervals:
                                break
                            point["relative_to_draw"]=m10_capture_phase(intervals)
                        frame=private/f"frame{i}.ppm"
                        monitor.dump(frame)
                        data=frame.read_bytes()
                        if a.keep_scanout is not None:
                            shutil.copyfile(frame,a.keep_scanout/frame.name)
                        at=round(time.monotonic()-capture_started,3)
                        try:
                            metrics=ppm_metrics(data,(proof["mode_width"],proof["mode_height"]))
                        except BlankScanout as blank:
                            metrics=blank.details
                            nontrivial=False
                        else:
                            nontrivial=True
                        mark=dict(metrics,sample=i,at=at,nontrivial=nontrivial,**point)
                        observations.append(mark)
                        if a.m10_shell_clock:
                            # A recognizable time change with panel and date
                            # fixed is stronger than a global light fraction.
                            clock=shell_clock_frame(data,metrics)
                            if clock:
                                mark["clock_regions"]=clock[0]
                                mark["sparse_shell_shape_matches"]=clock[2]
                                if clock[2]:
                                    # The welcome app and wallpaper change
                                    # the scene; compare like visual variants.
                                    tag=(clock[0]["variant"], *(clock[0][k]["mask_sha256"]
                                           for k in ("workspaces","date")))
                                    clock_ref=clock_refs.setdefault(tag,(mark,clock))
                                    change=clock_update_pair(clock_ref[1],clock)
                                    if change is not None:
                                        mark["clock_pixels_changed"]=change
                                        frames=[clock_ref[0],mark]
                        elif nontrivial and (not m10_route or
                                    all(f["capture_sha256"] != metrics["capture_sha256"] for f in frames)):
                            frames.append(metrics)
                        if len(frames)==2:
                            break
                        if i<limit:
                            time.sleep(4.5 if limit>8 else 4)
                    need(proc.wait(timeout=max(.1,end-time.monotonic()))==0,"QEMU did not power off cleanly")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
                proc.stdin.close()
                proc.stdout.close()
        serial = log_text(a.serial)
        if a.gles_control:
            verified=gles_control_evidence(serial)
            need(hash_of(a.rootfs)==root_digest,"the original rootfs changed")
            verified.update(rootfs_sha256=root_digest,rootfs_unchanged=True)
            with a.evidence.open("x") as f:
                json.dump(verified,f,indent=2,sort_keys=True); f.write("\n")
            print(json.dumps(verified,sort_keys=True))
            return
        if a.console_control:
            need([k for k, _ in control_markers(serial)] == ["red","blue"]
                 and len(observations)==2 and "SHIO_M6_RETURN=0" in serial
                 and "SHIO_M6_GRAPHICS=virtio-and-declarative-mesa" in serial
                 and "SHIO_M6_ERROR=" not in serial
                 and "SHIO_M6_EVIDENCE=" not in serial,
                 "guest control markers were incomplete or mixed with desktop evidence")
            verified={"stage":"QEMU generic virtio DRM VT positive control",
                      "denial_launched":False,"desktop_verified":False,
                      "virtual_scanout_control_pass":True,"control_observations":observations,
                      "rootfs_sha256":root_digest,"hardware_verified":False}
            need(hash_of(a.rootfs)==root_digest,"the original rootfs changed")
            with a.evidence.open("x") as f:
                json.dump(verified,f,indent=2,sort_keys=True); f.write("\n")
            print(json.dumps(verified,sort_keys=True))
            return
        guest_error=None
        try:
            verified=extract(serial,final=True)
        except ValueError as error:
            # Keep observations of a known M10 session after the fixture's
            # final status fails. An early positive session proof is not a
            # successful final desktop if the compositor has since exited.
            if not proof or proof.get("software_renderer_route") not in M10_ROUTES:
                raise
            verified=proof
            guest_error=str(error)[:220]
        verified["guest_final_ok"]=guest_error is None
        if guest_error:
            verified["guest_final_error"]=guest_error
        verified['compact_requested']=a.compact
        verified['compact_observed']=(verified['mode_width'],verified['mode_height'])==(800,600)
        # Cumulative snapshots, never sum repeated observations.
        verified['render_snapshots'] = [json.loads(row) for row in
            re.findall(r'M7_STATS=(\{[^\r\n]{1,2048}\})', serial)[:4]]
        traces = [json.loads(row) for row in
            re.findall(r'M8_TRACE=(\{[^\r\n]{1,4096}\})', serial)[:4]]
        if traces:
            verified["m8_trace_snapshots"] = traces
        digests = re.findall(r'M8_DIAGNOSTIC_SHA256=([0-9a-f]{64})(?:\r?\n)', serial)
        if digests:
            need(len(digests)==1,"ambiguous M8 diagnostic identity")
            need(verified.get("software_renderer_route")=="software-trace","unexpected diagnostic guest route")
            verified["m8_diagnostic_sha256"] = digests[0]
            verified["m8_trace_observed"] = bool(traces)
        m9_rules={"M9_OBSERVER_SHA256":"m9_observer_sha256","M9_REAL_ENGINE_SHA256":"m9_real_engine_sha256"}
        for marker,key in m9_rules.items():
            vals=re.findall(marker+r'=([0-9a-f]{64})(?:\r?\n)',serial)
            if vals:
                need(len(vals)==1 and verified.get("software_renderer_route") in DIAGNOSTIC_ROUTES,
                     "ambiguous M9 process or engine identity")
                verified[key]=vals[0]
        if verified.get("software_renderer_route") in DIAGNOSTIC_ROUTES:
            need(all(k in verified for k in m9_rules.values()),"missing M9 observer or engine digest")
            verified["m9_trace_snapshots"]=[json.loads(v) for v in
                re.findall(r'M9_STATS=(\{[^\r\n]{1,6144}\})',serial)[:12]]
        if verified.get("software_renderer_route") in M10_ROUTES:
            verified["m10_live_samples"]=[json.loads(v) for v in
                re.findall(r'M10_LIVE=(\{[^\r\n]{1,2048}\})',serial)[:14]]
            verified["m10_debug_tools"] = re.findall(r'M10_DEBUG_TOOLS=(perf:[01],gdb:[01])', serial)[:1]
            verified["m10_context"] = list(dict.fromkeys(re.findall(
                r'M10_CONTEXT=(renderer=(?:llvmpipe|softpipe|other) es=\d{1,2}\.\d{1,2} '
                r'mesa=\d{1,3}\.\d{1,3}\.\d{1,3})(?:\r?\n)',serial)))[:3]
            verified["m10_exit_flags"]=[json.loads(v) for v in
                re.findall(r'M10_EXIT_FLAGS=(\{[^\r\n]{1,2048}\})',serial)[:2]]
            verified["distinct_scanouts_required"] = True
            verified["vm_vcpus"] = a.vcpus
            verified["early_scanout_window"] = a.m10_early
            verified["user_only_perf_requested"] = a.m10_profile
            verified["shell_clock_proof_requested"] = a.m10_shell_clock
            if a.m10_shell_clock:
                verified["shell_clock_pair_sample_numbers"]=[f["sample"] for f in frames]
                verified["shell_clock_regions_1280x800"]={"sparse":SHELL_REGIONS,"full":PANEL_REGIONS}
            verified["first_present_call_observed"] = any(
                s.get("loss_free") and (s.get("counts",{}).get("ffi.present_view.enter",0)>0 or
                                       s.get("counts",{}).get("ffi.present_gl.enter",0)>0)
                for s in verified["m9_trace_snapshots"])
            verified["native_publish_from_model_logged"] = any(
                s.get("ready_published",0)>0 for s in verified["render_snapshots"])
    need(hash_of(a.rootfs)==root_digest,"the original rootfs changed")
    verified.update({"readonly_scanout_samples":frames,"scanout_observations":observations,
                     "virtual_scanout_verified":len(frames)==2,
                     "rootfs_sha256":root_digest,"rootfs_unchanged":True,
                     "shipped_accounts_locked":True,"isolated_guest":True,
                     "renderer_mode":"Mesa software via generic virtio GPU",
                     "hardware_acceleration_verified":False,"elapsed_seconds":round(time.monotonic()-now,2)})
    if verified.get("software_renderer_route")=="software-m11":
        if guest_error is None:
            try:
                verified["m11_board"]=m11_board_probe(serial)
                verified["m11_native_display"]=m11_native_display(serial)
            except ValueError as error:
                guest_error=str(error)
        verified["m11_joint_verified"]=guest_error is None and len(frames)==2
    m10_present_gate=(verified.get("software_renderer_route") not in M10_ROUTES
                      or verified.get("first_present_call_observed",False))
    if verified.get("software_renderer_route") in M10_ROUTES:
        verified["native_present_success"] = any(
            s.get("loss_free") and any((p.get("return") or {}).get("value")==1 for p in
                (s.get("latest_damage") or {}).get("present_callback_pairs",()))
            for s in verified["m9_trace_snapshots"])
        if a.m10_shell_clock:
            if verified.get("software_renderer_route")=="software-m11":
                m10_present_gate=m10_present_gate and bool(verified.get("m11_native_display"))
            else:
                m10_present_gate=m10_present_gate and verified["native_present_success"]
        verified["m10_desktop_end_to_end_verified"] = len(frames)==2 and m10_present_gate and guest_error is None
        if verified.get("software_renderer_route")=="software-m11":
            verified["m11_joint_verified"]=verified["m11_joint_verified"] and m10_present_gate
    if standard_boot is not None:
        try:
            verified["m14_stage1"]=standard_boot.verify_serial(serial)
        except ValueError as error:
            guest_error=str(error)
        if guest_error is not None:
            verified["guest_final_error"]=guest_error
    if len(frames)!=2 or not m10_present_gate or guest_error:
        partial=a.evidence.with_name(a.evidence.name+".partial.json")
        need(partial.resolve() not in {p.resolve() for p in (a.rootfs,a.payload,a.kernel,a.serial,a.evidence)},
             "partial evidence would overlap a fixture input or output")
        with partial.open("x") as f:
            json.dump(verified,f,indent=2,sort_keys=True); f.write("\n")
        raise ValueError(guest_error or ("Wayland and MCP verified; did not capture two populated desktop scanouts"
                         if len(frames)!=2 else "visible frames observed, but native present was not recorded"))
    with a.evidence.open("x") as f:
        json.dump(verified,f,indent=2,sort_keys=True); f.write("\n")
    print(json.dumps(verified,sort_keys=True))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("qemu","kernel","rootfs","payload","serial","evidence"):
        p.add_argument("--"+k,required=True,type=Path)
    p.add_argument("--qemu-data-dir",nargs="*",default=[],type=Path)
    p.add_argument("--keep-scanout",type=Path,help="Optional local synthetic fixture outputs; do not upload.")
    p.add_argument("--timeout",default=255,type=int)
    p.add_argument("--vcpus",type=int,choices=(2,4,6),default=2,
                   help="Explicit VM-only virtual CPU comparison")
    p.add_argument("--m10-early",action="store_true",help="Restage the original M10 early capture window")
    p.add_argument("--m10-profile",action="store_true",help="Opt-in self-only user perf (no permission changes)")
    p.add_argument("--m10-shell-clock",action="store_true",
                   help="Qualify the pinned sparse Denial GUI via natural clock glyphs, without simulated input")
    p.add_argument('--compact',action='store_true',help='Request 800x600; actual mode is read back from Denial')
    control=p.add_mutually_exclusive_group()
    control.add_argument('--console-control',action='store_true',help='Collect the independent VT color control (no desktop)')
    control.add_argument('--gles-control',action='store_true',help='Collect the independent synthetic offscreen GLES control (no desktop)')
    try:
        run(p.parse_args())
    except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired) as err:
        print(type(err).__name__+": "+str(err).split("\n",1)[0],file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
