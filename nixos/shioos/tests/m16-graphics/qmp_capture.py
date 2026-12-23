"""Bounded QMP screenshot capture and a real, naturally changing Denial clock gate."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from fixed_display_metrics import BlankScanout, StdioMonitor, clock_update_pair, ppm_metrics, shell_clock_frame


def run(cmd,out,serial,limit,err):
    """Capture only after the guest reports actual fenced KMS on its desktop."""
    t0 = time.monotonic()
    frames = out / "frames-private"
    frames.mkdir(mode=0o700)
    obs=[]
    tfirst=last=None
    proc=subprocess.Popen([*cmd,"-qmp","stdio"],
                          stdout=subprocess.PIPE,stderr=err,stdin=subprocess.PIPE)
    try:
        monitor=StdioMonitor(proc)
        while time.monotonic()-t0<limit and proc.poll() is None:
            text=serial.read_text(errors="replace") if serial.is_file() else ""
            now=time.monotonic()
            if tfirst is None and "M15_CAPTURE_START=real-fenced-guest-KMS" in text:
                tfirst=now
            if tfirst is not None and (last is None or now-last>=9) and len(obs)<18:
                try:
                    frame=frames/f"frame-{len(obs)+1:02}.ppm"
                    monitor.dump(frame)
                    if frame.is_file() and frame.stat().st_size<=4_000_000:
                        data=frame.read_bytes()
                        try:
                            item=ppm_metrics(data,(1280,800))
                        except BlankScanout as e:
                            item=e.details
                            obs.append(dict(path=frame.name,at=round(now-tfirst,3),metrics=item,nontrivial=False))
                        else:
                            obs.append(dict(path=frame.name,at=round(now-tfirst,3),metrics=item,nontrivial=True))
                except (OSError,ValueError,KeyError,EOFError) as e:
                    if "M15_CAPTURE_END=stable-same-session" not in text:
                        print(type(e).__name__+": QMP screenshot unavailable",file=sys.stderr)
                last=now
            time.sleep(.5)
        return (proc.poll(),obs)
    except (OSError,ValueError,EOFError) as error:
        print(type(error).__name__+": no supported QMP stdio session",file=sys.stderr)
        return (proc.poll(),obs)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=8)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        if proc.stdin: proc.stdin.close()
        if proc.stdout: proc.stdout.close()


def matched_clock(out,obs):
    phases={}
    for m in obs:
        frame=out/"frames-private"/m["path"]
        data=frame.read_bytes()
        if m["nontrivial"] is False:
            try:
                ppm_metrics(data,(1280,800))
            except BlankScanout as e:
                if e.details != m["metrics"]:
                    raise ValueError("recorded blank scanout digest changed")
                continue
            raise ValueError("recorded blank scanout was not blank")
        local=ppm_metrics(data,(1280,800))
        if local!=m["metrics"]:
            raise ValueError("original QMP screenshot digest or metrics changed")
        probe=shell_clock_frame(data,local)
        if not probe or not probe[2] or probe[0]["variant"]!="full-panel-clock": continue
        key=tuple(probe[0][k]["mask_sha256"] for k in ("workspaces","date"))
        before,p0=phases.setdefault(key,(m,probe))
        changed=clock_update_pair(p0,probe)
        if (changed is not None and before["at"]<m["at"]
                and before["metrics"]["capture_sha256"]!=local["capture_sha256"]):
            return {"changed_clock_pixels":changed,"before":before,"after":m,
                    "dimensions":[1280,800],"separate_real_qmp_captures":True,
                    "method":"unchanged workspace/date mask plus changed natural clock mask"}
    return None
