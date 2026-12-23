"""Bounded ledger for the disposable M9 engine observer, never dump process memory."""
import os
from pathlib import Path
import re

LIMIT = 2048
EVENTS = frozenset((
    "engine.run", "probe.opengl_wired", "probe.table_wired", "probe.real_engine_missing",
    "probe.table_passthrough", "probe.run_passthrough", "probe.compositor_passthrough",
    "ffi.make_current", "ffi.clear_current", "ffi.damage", "ffi.target_create",
    "ffi.present_gl", "ffi.present_view", "raster.task_post", "raster.task_run",
    "raster.task_unobserved", "trace.limit", "resolve.changed",
    "m10.state_probe_begin", "m10.state_probe_end",
))
GL = frozenset(("glBindFramebuffer", "glCheckFramebufferStatus", "glFramebufferTexture2D",
    "glBindTexture", "glCompileShader", "glLinkProgram", "glClear", "glDrawElements",
    "glDrawArrays", "glFlush", "glFinish", "glClientWaitSync", "glWaitSync"))
PATTERN = re.compile(r"SHIO_M9 seq=(\d{1,5}) us=(\d{1,16}) pid=(\d{1,10}) tid=(\d{1,10})"
    r" point=([a-zA-Z0-9_.]{1,40}) phase=(enter|return|mark) call=(\d{1,5}) value=(-?\d{1,19})")


def parse_stat(s):
    end = s.rfind(")")
    if end < 0:
        raise ValueError("invalid stat")
    a = s[end+2:].split()
    if len(a) < 20 or a[0] not in {"R","S","D","I","T","t","Z","X","P","K","W"}:
        raise ValueError("invalid task state")
    return a[0], int(a[11])+int(a[12]), int(a[19])


def inspect_thread(pid, tid, root=Path("/proc"), uid=None, clock_hz=None):
    """Only read the existing fixture user's verified Denial TID; no ptrace."""
    if not (1 < pid < 2**31 and 1 < tid < 2**31):
        return {"observed":False}
    uid = os.geteuid() if uid is None else uid
    try:
        p=root/str(pid)
        if (p/"comm").read_text().rstrip()!="deniald":
            return {"observed":False}
        t=p/"task"/str(tid)
        attrs={k:v.strip() for k,v in (line.split(":",1) for line in
            (t/"status").read_text().splitlines() if ":" in line)}
        if (int(attrs["Tgid"]) != pid or attrs["Uid"].split() != [str(uid)]*4 or
                attrs.get("NoNewPrivs") != "1" or any(int(attrs[k],16) != 0 for k in
                ("CapEff","CapPrm","CapBnd"))):
            return {"observed":False}
        state,ticks,start=parse_stat((t/"stat").read_text())
    except (OSError,ValueError,KeyError):
        return {"observed":False}
    hz=os.sysconf("SC_CLK_TCK") if clock_hz is None else clock_hz
    try:
        wait=(t/"wchan").read_text().strip()
    except OSError:
        wait=None
    if not wait or wait=="0" or re.fullmatch(r"[a-zA-Z0-9_.]{1,72}",wait) is None:
        wait=None
    try:
        run_nanos, wait_nanos, slices = map(int,(t/"schedstat").read_text().split())
        timing={"run_ns":run_nanos,"wait_ns":wait_nanos,"slices":slices}
    except (OSError,ValueError):
        timing=None
    return {"observed":True,"state":state,"cpu_ticks":ticks,"clock_hz":hz,
            "start_ticks":start,"wchan":wait,"schedstat":timing}


def summarize(text,truncated=False,live_proc=False):
    events={}
    pids=set()
    invalid=0
    for line in text.splitlines():
        if not line.startswith("SHIO_M9 "):
            continue
        m=PATTERN.fullmatch(line)
        if not m:
            invalid+=1
            continue
        seq,us,pid,tid,point,phase,call,value=m.groups()
        seq,us,pid,tid,call,value=map(int,(seq,us,pid,tid,call,value))
        allowed=point in EVENTS or (point.startswith("gl.") and point[3:] in GL) or (
            point.startswith("resolve.") and point[8:] in GL)
        if (not allowed or seq in events or not 0<seq<=LIMIT+1 or not 1<pid<2**31 or not 1<tid<2**31
            or (phase=="enter" and call!=seq) or (phase=="return" and not 0<call<seq)
            or (phase=="mark" and call) or ((point=="trace.limit")!=(seq==LIMIT+1))):
            invalid+=1
            continue
        events[seq]=(seq,us,pid,tid,point,phase,call,value)
        pids.add(pid)
    ordered=[events[n] for n in sorted(events)]
    closes={}
    counts={}
    for x in ordered:
        n,us,pid,tid,point,phase,call,value=x
        if phase=="return":
            start=events.get(call)
            if not start or start[2:6]!=(pid,tid,point,"enter") or us<start[1] or call in closes:
                invalid+=1
                continue
            closes[call]=x
        counts[point+"."+phase]=counts.get(point+"."+phase,0)+1
    gaps=max(events,default=0)-len(events)
    saturated=LIMIT+1 in events
    coherent=bool(events) and len(pids)==1 and not (gaps or invalid or saturated or truncated)
    resolved=sorted({x[4][8:] for x in ordered if x[4].startswith("resolve.")
            and x[4][8:] in GL and x[5]=="mark" and x[7]==1})
    good_damage=[s for s in ordered if s[4:6]==("ffi.damage","enter") and s[7]==1
                 and s[0] in closes and closes[s[0]][7]>=0]
    def item(x):
        return {"seq":x[0],"us":x[1],"value":x[7]}
    latest=None
    if coherent and good_damage:
        start=good_damage[-1]
        end=closes[start[0]]
        later=[x for x in ordered if x[0]>end[0] and x[2]==start[2] and x[3]==start[3]]
        gl_entries=[x for x in later if x[4].startswith("gl.") and x[5]=="enter"]
        after=[]
        for x in gl_entries[:12]:
            after.append({"name":x[4],"enter":item(x),
                          "return":item(closes[x[0]]) if x[0] in closes else None})
        before=[x for x in ordered if x[0]<start[0] and x[2:4]==start[2:4]
                and x[4:6]==("ffi.target_create","enter") and x[0] in closes and closes[x[0]][7]==1]
        presents=[x for x in ordered if x[0]>end[0] and x[2]==start[2]
                  and x[4] in ("ffi.present_gl","ffi.present_view") and x[5]=="enter"]
        tasks=[x for x in later if x[4:6]==("raster.task_run","enter")]
        tasks_posted=[x for x in ordered if x[0]<start[0] and x[2:4]==start[2:4] and
                      x[4:6]==("raster.task_post","enter") and x[0] in closes and closes[x[0]][7]==0]
        done=set(x[7] for x in ordered if x[4:6]==("raster.task_run","enter"))
        clears=[x for x in later if x[4:6]==("ffi.clear_current","enter")]
        latest={"enter":item(start),"return":item(end),"raster_tid":start[3],
                "target_create_return":item(closes[before[-1][0]]) if before else None,
                "gl_calls_count":len(gl_entries),"first_gl_calls":after,
                "last_pending_gl":({"name":s[4],"enter":item(s)}
                     if (s:=next((x for x in reversed(gl_entries) if x[0] not in closes),None)) else None),
                "first_present":(dict(name=presents[0][4],**item(presents[0])) if presents else None),
                "present_callback_pairs":[{"name":p[4],"enter":item(p),
                    "return":item(closes[p[0]]) if p[0] in closes else None} for p in presents[:7]],
                "first_clear":item(clears[0]) if clears else None,
                "first_task_run":item(tasks[0]) if tasks else None,
                "queued_task_no_run_observed":any(x[0] not in done for x in tasks_posted)}
        if live_proc:
            latest["thread_sample"]=inspect_thread(start[2],start[3])
    return {"records":len(events),"loss_free":coherent,"missing_seq":gaps,"invalid":invalid,
            "saturated":saturated,"input_truncated":truncated,"counts":counts,"wrapped_GL":resolved,
            "nonzero_damage_returns":len(good_damage),"latest_damage":latest}
