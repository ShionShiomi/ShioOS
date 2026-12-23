#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fixed harmless test application, not installed as a general caller action."""
import os,resource,signal,sys,time

mode=sys.argv[1]
if mode=="app":
    # The trusted test packager provides the one fixed temporary marker path.
    with open(sys.argv[2],"w",encoding="ascii") as f:f.write("fixture-started\n")
    if len(sys.argv)>3 and sys.argv[3]=="ignore-term":
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
    while True:time.sleep(.05)
elif mode=="short":
    time.sleep(.12)
elif mode=="hang":
    while True:time.sleep(.1)
elif mode=="flood":
    sys.stdout.buffer.write(b"A"*140000);sys.stdout.buffer.flush()
elif mode=="flood-stderr":
    sys.stderr.buffer.write(b"B"*140000);sys.stderr.buffer.flush()
elif mode=="fail":
    print("fixture failure",file=sys.stderr);sys.exit(7)
elif mode=="pdeath":
    # Observe the actual kernel attribute after guarded exec, not a mock.
    import ctypes
    signum=ctypes.c_int(0)
    assert ctypes.CDLL(None).prctl(2,ctypes.byref(signum),0,0,0)==0
    print(signum.value)
elif mode=="caps":
    with open("/proc/self/status",encoding="ascii") as f:
        values={line.split(":",1)[0]:line.split(":",1)[1].strip() for line in f if ":" in line and line.split(":",1)[0] in ("NoNewPrivs","CapEff")}
    print(values.get("NoNewPrivs"),values.get("CapEff"),resource.getrlimit(resource.RLIMIT_NPROC)[0],resource.getrlimit(resource.RLIMIT_CORE)[0])
elif mode=="file-limit":
    # Synthetic anonymous file in an existing test directory, unlink before
    # write; expected error or signal on exceeding the hard byte limit.
    import tempfile
    with tempfile.TemporaryFile(dir=sys.argv[2]) as f:
        try:f.write(b"A"*131072);f.flush()
        except OSError:sys.exit(9)
    sys.exit(10)
else:sys.exit(2)
