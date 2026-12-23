"""Bounded same-user timing of the first observed indexed draw in test QEMU.
No attach, raw program counters, register dumps, process memory or GL replay.
"""
import json
import os
from pathlib import Path
import re
import stat
from runpy import run_path
import sys
import time

_m9 = run_path(str(Path(__file__).with_name("m9_stats.py") if
                   Path(__file__).with_name("m9_stats.py").is_file() else
                   Path(__file__).parent.parent/"m9"/"m9_stats.py"))
PATTERN, inspect_thread = _m9["PATTERN"], _m9["inspect_thread"]

LIMIT = 4 * 1024 * 1024
FIRST = ("gl.glDrawElements", "enter")
OFFSETS = (0, .25, .75, 1.5, 3, 5, 8, 12, 18, 24, 32)
INPUT = re.compile(r"SHIO_M10_INPUT pid=(\d{1,10}) tid=(\d{1,10}) mode=(\d{1,10}) "
    r"count=(-?\d{1,10}) type=(\d{1,10}) index_nonzero=([01]) "
    r"ebo=([01]) fbo=([01]) vao=([01]) program=([01]) texture=([01]) "
    r"w=(\d{1,5}) h=(\d{1,5}) flags=(\d{1,2}) observed=([01]) "
    r"renderer=(llvmpipe|softpipe|other) es=(\d{1,3}\.\d{1,3}) "
    r"mesa=(\d{1,3}\.\d{1,3}\.\d{1,3})")
PROFILE = re.compile(r"SHIO_M10_PROFILE errno=(\d{1,3}) samples=(\d{1,5}) chains=(\d{1,5}) "
    r"invalid=(\d{1,5}) leaf=(\d{1,5}(?:,\d{1,5}){6}) chain=(\d{1,5}(?:,\d{1,5}){6})")
LIBS=("LLVM","Gallium","Mesa-EGL","Flutter","Denial","libc","other")
FIELDS = ("mode","count","type","index_nonzero","ebo","fbo","vao","program",
          "texture","w","h","flags","observed","renderer","es","mesa")


def same_child(pid, parent, exe, root=Path("/proc")):
    if not (1 < pid < 2**31 and 1 < parent < 2**31 and exe.is_absolute()):
        return False
    try:
        proc = root / str(pid)
        attrs = dict(x.split(":",1) for x in (proc / "status").read_text().splitlines() if ":" in x)
        return (int(attrs["PPid"]) == parent and (proc / "exe").readlink() == exe
                and attrs["Uid"].split() == [str(os.geteuid())] * 4)
    except (OSError, ValueError, KeyError):
        return False


def open_log(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    fstat = os.fstat(fd)
    if not stat.S_ISREG(fstat.st_mode) or fstat.st_uid != os.geteuid():
        os.close(fd)
        raise ValueError("not the fixture user's log")
    return os.fdopen(fd, "rb", buffering=0)


class Ledger:
    def __init__(self):
        self.pending = b""
        self.total = 0
        self.ident = None
        self.draw = None
        self.exit_us = None
        self.params = None
        self.meta_count = 0
        self.profile = None

    def fetch(self, fd):
        chunk = fd.read(1 + LIMIT - self.total)
        self.total += len(chunk)
        if self.total > LIMIT:
            raise ValueError("fixture log too long")
        lines = (self.pending + chunk).split(b"\n")
        self.pending = lines.pop()
        if len(self.pending) > 16 * 1024:
            raise ValueError("fixture line too long")
        for raw in lines:
            self.parse(raw.decode("utf-8", errors="replace"))

    def parse(self, line):
        meta = INPUT.fullmatch(line)
        if meta:
            self.meta_count += 1
            args = meta.groups()
            self.ident = tuple(map(int, args[:2]))
            self.params = dict(zip(FIELDS, [*map(int,args[2:15]), *args[15:]]))
            return
        prof = PROFILE.fullmatch(line)
        if prof:
            err,n,nc,invalid=map(int,prof.groups()[:4])
            leaf,chain=[list(map(int,x.split(","))) for x in prof.groups()[4:]]
            if n==sum(leaf) and nc<=n and max(chain)<=nc and self.draw and self.exit_us:
                self.profile={"errno":err,"samples":n,"with_additional_frame":nc,"invalid":invalid,
                              "leaf":dict(zip(LIBS,leaf)),"chain":dict(zip(LIBS,chain))}
            return
        m = PATTERN.fullmatch(line)
        if not m:
            return
        seq, us, pid, tid, name, phase, call, _ = m.groups()
        seq, us, pid, tid, call = map(int,(seq, us, pid, tid, call))
        if self.draw is None and (name, phase)==FIRST and seq==call:
            self.draw = seq, us, pid, tid
        if self.draw and (name, phase)==(FIRST[0],"return") and (call,pid,tid)==(
                self.draw[0],self.draw[2],self.draw[3]) and us >= self.draw[1] and seq > call:
            self.exit_us = us

    def bound_params(self):
        return self.params if self.draw and self.ident==self.draw[2:] and self.meta_count==1 else None


def emit(x):
    print("M10_LIVE="+json.dumps(x, separators=(",",":"), sort_keys=True), flush=True)


def run(path, parent, exe, profile=False):
    ledger = Ledger()
    with open_log(path) as fd:
        cutoff = time.monotonic() + 190
        while not ledger.draw and time.monotonic() < cutoff:
            ledger.fetch(fd)
            if not ledger.draw:
                time.sleep(.25)
        if ledger.draw is None:
            emit({"point":"not-observed","reason":"no-indexed-draw-in-live-window"})
            return
        seq, entered_us, pid, tid = ledger.draw
        if not same_child(pid, parent, exe):
            emit({"point":"not-observed","reason":"identity-or-parent-check"})
            return
        emit({"point":"draw","seq":seq,"at_us":entered_us,
              "params":ledger.bound_params(),"proof":"own-launcher-child"})
        now = time.monotonic()
        identity_start = None
        prev_ticks = None
        prev_eligible_us = None
        for i, offset in enumerate(OFFSETS, 1):
            time.sleep(max(0, now+offset-time.monotonic()))
            ledger.fetch(fd)
            if not same_child(pid, parent, exe):
                emit({"point":"end","reason":"original-child-exited","seq":seq})
                return
            before_us = time.monotonic_ns() // 1000
            info = inspect_thread(pid, tid)
            at_us = time.monotonic_ns() // 1000
            ledger.fetch(fd)
            if ledger.exit_us is not None and ledger.exit_us < at_us:
                emit({"point":"return","seq":seq,"duration_us":ledger.exit_us-entered_us})
                if profile:
                    profile_until=time.monotonic()+3
                    while ledger.profile is None and time.monotonic()<profile_until:
                        time.sleep(.10)
                        ledger.fetch(fd)
                    emit({"point":"user-perf","seq":seq,"report":ledger.profile})
                return
            if not info.get("observed"):
                emit({"point":"end","reason":"thread-observation-unavailable","seq":seq})
                return
            if identity_start is None:
                identity_start = info["start_ticks"]
            if info["start_ticks"]!=identity_start:
                emit({"point":"end","reason":"identity-changed","seq":seq})
                return
            if before_us < entered_us:
                raise ValueError("draw and proc use different monotonic timelines")
            ticks = info["cpu_ticks"]
            if prev_ticks is not None and (ticks < prev_ticks or before_us < prev_eligible_us):
                raise ValueError("unexpected non-monotonic thread counters")
            change = ticks-prev_ticks if prev_ticks is not None else None
            emit({"point":"sample","seq":seq,"i":i,"delay_us":at_us-entered_us,
                  "read_us":at_us-before_us,"cpu_ticks":ticks,"delta_ticks":change,
                  "clock_hz":info["clock_hz"],"state":info["state"],"wchan":info["wchan"],
                  "schedstat":info["schedstat"]})
            prev_ticks, prev_eligible_us = ticks, at_us
        emit({"point":"end","reason":"sample-window-completed-without-paired-return","seq":seq})


def exit_flags(path):
    """Closed list of exit signals, never forward logs, paths, or backtraces."""
    rules={
        "fatal_error":r"(?m)^deniald: fatal error:",
        "panic":r"panicked at",
        "egl_error":r"EGL_BAD_[A-Z_]+",
        "raster-timeout":r"(?i)(?:raster|flutter).{0,120}(?:timed out|deadline|timeout)",
        "startup-timeout":r"(?i)(?:startup|first frame).{0,120}(?:timed out|deadline|timeout)",
        "commit-watchdog":r"expired completion-tagged output authorization after watchdog timeout",
        "native-fence-create":r"required Flutter native fence creation failed|could not create the required Flutter native fence:",
        "native-fence-export":r"required Flutter native fence export failed|could not export the required Flutter native fence:",
        "native-fence-current":r"could not bind raster EGL context for Flutter native fence",
        "native-fence-procs":r"could not load GLES procs for Flutter native fence:",
        "output-slot-no-longer-rendering":r"Flutter presented an? (?:unchanged )?output FBO that was not rendering",
        "render-queue-limit":r"Flutter [a-zA-Z0-9_ -]{1,48} queue exceeded its safety limit",
        "cross-gpu-present":r"cross-GPU presentation transfer failed",
        "emulator-permission":r"Permission denied",
    }
    with open_log(path) as f:
        data=f.read(LIMIT+1)
    if len(data)>LIMIT:
        data=data[:LIMIT]
    sample=data.decode(errors="replace")
    flags={n:sum(1 for _ in re.finditer(p,sample)) for n,p in rules.items()}
    print("M10_EXIT_FLAGS="+json.dumps(flags,sort_keys=True,separators=(",",":")),flush=True)


if __name__ == "__main__":
    try:
        if len(sys.argv)==3 and sys.argv[1]=="--exit-flags":
            exit_flags(Path(sys.argv[2]))
        else:
            run(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]), len(sys.argv)==5 and sys.argv[4]=="profile")
    except (IndexError, OSError, ValueError) as err:
        # Normal test failure, not a reason to change privilege or leave logs.
        emit({"point":"not-observed","reason":type(err).__name__})
        sys.exit(2)
