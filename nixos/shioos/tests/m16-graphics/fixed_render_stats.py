"""Aggregate Denial's interval counters from one bounded guest log snapshot."""
import json
import os
import re
import stat
import sys

KEYS = ('ready_published', 'ready_with_fence', 'fence_signals', 'real_submissions',
        'presentations', 'physical_presentations', 'estimated_presentations')
LIMIT = 16 * 1024 * 1024
UPSTREAM = {
    'frame_scheduler': ('output_ticks', 'dirty_output_ticks', 'render_requests',
                        'scheduler_unavailable_ticks', 'target_unavailable_ticks'),
    'embedder': ('presented_outputs', 'empty_transactions', 'raster_restarts',
                 'target_blocked_ready', 'target_blocked_exhausted'),
}
SIGNALS = ('Unhandled Exception', 'Dart Error', 'Failed to load', 'EGL_BAD_',
           'GL_INVALID_', 'panicked at', 'No such file', 'Permission denied',
           'ERROR', 'Exception caught', 'Unable to load asset', 'Failed to initialize',
           'TimeoutException', 'PlatformException', 'FileSystemException', 'SocketException',
           'PathNotFoundException', 'LateInitializationError', 'Bad state:', 'Null check operator')


TRACE_NAMES = frozenset(("trace.limit", "ffi.damage", "ffi.make_current", "ffi.clear_current",
    "broker.damage", "broker.lookup_return", "ffi.present", "ffi.present_view",
    "raster.sentinel_post", "raster.sentinel_run", "ticket.begin", "ticket.complete"))
TRACE_LIMIT = 4096
_TRACE = re.compile(r"SHIO_M8 seq=(\d{1,5}) us=(\d{1,15}) tid=ThreadId\((\d{1,8})\)"
                    r" event=([a-z_.]{1,32}) phase=(enter|return|aborted|mark)"
                    r" call=(\d{1,5}) value=(-?\d{1,19})")


def trace_summary(data):
    """Join paired callbacks on id+thread+name; missing events are not a hang proof."""
    events = {}
    invalid = 0
    for row in data.splitlines():
        line = row.strip()
        if not line.startswith("SHIO_M8 "):
            continue
        m = _TRACE.fullmatch(line)
        if not m:
            invalid += 1
            continue
        seq, us, tid, name, phase, call, value = m.groups()
        seq, us, tid, call, value = map(int, (seq, us, tid, call, value))
        if (name not in TRACE_NAMES or seq in events or not 1 <= seq <= TRACE_LIMIT + 1
                or (phase == "enter" and seq != call) or (phase == "mark" and call)
                or (phase in {"return", "aborted"} and not 0 < call < seq)
                or ((name == "trace.limit") != (seq == TRACE_LIMIT + 1))):
            invalid += 1
            continue
        events[seq] = (seq, us, tid, name, phase, call, value)
    if not events and not invalid:
        return None
    ordered = [events[n] for n in sorted(events)]
    exits = {}
    counts = {}
    for rec in ordered:
        seq, _, tid, name, phase, call, _ = rec
        if phase in {"return", "aborted"}:
            start = events.get(call)
            if not start or start[2:5] != (tid, name, "enter") or rec[1] < start[1] or call in exits:
                invalid += 1
                continue
            exits[call] = rec
        key = name + "." + phase
        counts[key] = counts.get(key, 0) + 1
    losses = max(events, default=0) - len(events)
    saturated = TRACE_LIMIT + 1 in events
    loss_free = not invalid and not losses and not saturated
    damages = [e for e in ordered if e[3:5] == ("ffi.damage", "enter") and e[6] == 1]

    def at(e):
        return {"seq": e[0], "us": e[1], "tid": e[2], "value": e[6]}

    def observation(start):
        close = exits.get(start[0])
        it = (e for e in ordered if e[0] > start[0] and e[2] == start[2])
        broker = broker_ret = broker_lookup = present = sentinel = clearance = None
        for e in it:
            if e[3:5] == ("ffi.damage", "enter"):
                break
            if (not close or e[0] < close[0]):
                if e[3:5] == ("broker.damage", "enter") and not broker:
                    broker = e
                    broker_ret = exits.get(broker[0])
                if e[3:5] == ("broker.lookup_return", "mark") and not broker_lookup:
                    broker_lookup = e
            elif close[4] == "return":
                if (e[3] in {"ffi.present_view", "ffi.present"} and e[4] == "enter" and not present):
                    present = {"name": e[3], "at": at(e), "exit": at(exits[e[0]]) if e[0] in exits else None}
                if e[3:5] == ("raster.sentinel_run", "enter") and not sentinel:
                    sentinel = at(e)
                if e[3:5] == ("ffi.clear_current", "enter") and not clearance:
                    clearance = at(e)
        return {"entered": at(start), "exit": {"phase": close[4], **at(close)} if close else None,
                "broker_entered": at(broker) if broker else None,
                "broker_exit": {"phase": broker_ret[4], **at(broker_ret)} if broker_ret else None,
                "broker_lookup_return": at(broker_lookup) if broker_lookup else None,
                "same_thread_first_present": present,
                "same_thread_sentinel": sentinel, "same_thread_clear": clearance}

    corr = ([observation(damages[0]), observation(damages[-1])] if len(damages) > 1
            else [observation(damages[0])] if damages else [])
    return {"records": len(events), "invalid": invalid, "missing_seq": losses, "saturated": saturated,
            "loss_free": loss_free, "nonzero_damage_enters": len(damages),
            "counts": counts, "first_latest_nonzero_damage": corr}


def summarize(data):
    totals = {}
    last_pool = {}
    stages = []
    events = 0
    acquired_tx = None
    ids = set()
    intervals = 0
    audit_lines = 0
    info_lines = 0
    for line in data.splitlines():
        line = re.sub(r'\x1b\[[0-9;]*m', '', line)
        if 'SHIO_GL ' in line:
            event = re.fullmatch(r'SHIO_GL (begin|idle|retired|create|acquired|bound|store|collect|view|present|presenting|fence|damage|ready|publish|release)(?: tx=(\d{1,15}))?',line.strip())
            if event:
                events += 1
                stages = stages[-23:] + [event[1]]
                if event[1] == 'acquired' and event[2]:
                    acquired_tx = int(event[2])
            continue
        if 'SHIO_POOL sample=' in line:
            fields = dict(re.findall(r'\b([a-z_]+)=(\d{1,15})\b', line))
            last_pool = {k:int(fields[k]) for k in ('sample','missing','auth','tagged','active',
                'free','held','rendering','replaying','transferring','ready','pending','tx') if k in fields}
            continue
        for signal in SIGNALS:
            if signal in line:
                totals[signal] = totals.get(signal, 0) + 1
        if 'expired completion-tagged output authorization' in line:
            ids.update(re.findall(r'\bcompletion_id=(\d+)\b', line))
        info_lines += int('INFO' in line)
        audit_lines += int('render_audit' in line)
        if 'render_audit' not in line:
            continue
        fields = dict(re.findall(r'\b([a-z_]+)=(\d{1,15})(?=\s|$|,)', line))
        for source, keys in UPSTREAM.items():
            if source in line:
                for key in keys:
                    if key in fields:
                        totals[key] = totals.get(key, 0) + int(fields[key])
        if 'output_scheduler' not in line or 'ready_published' not in fields:
            continue
        intervals += 1
        for key in KEYS:
            if key in fields:
                totals[key] = totals.get(key, 0) + int(fields[key])
    if last_pool:
        totals['broker'] = last_pool
    if events:
        totals.update(gl_events=events,gl_tail=stages,acquired_tx=acquired_tx)
    return dict(intervals=intervals, watchdog_ids=len(ids), info_lines=info_lines,
                audit_lines=audit_lines, **totals)


if __name__ == '__main__':
    fd = os.open(sys.argv[1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SystemExit(2)
        buf = f.read(LIMIT + 1)
    data = buf[:LIMIT].rpartition(b'\n')[0].decode(errors='replace')
    result = summarize(data)
    result['truncated'] = len(buf) > LIMIT
    print('M7_STATS=' + json.dumps(result, separators=(',', ':')))
    if sys.argv[2:] == ['--first-fence-kms'] and result.get('physical_presentations', 0) > 0:
        import runpy
        from pathlib import Path
        runpy.run_path(str(Path(__file__).with_name('first_fence.py')))['fenced_ready'](result)
    trace = trace_summary(data)
    if trace is not None:
        trace["input_truncated"] = len(buf) > LIMIT
        trace["loss_free"] &= not trace["input_truncated"]
        print('M8_TRACE=' + json.dumps(trace, separators=(',', ':')))
    if "SHIO_M9 seq=" in data:
        import runpy
        from pathlib import Path
        analyze = runpy.run_path(str(Path(__file__).with_name("m9_stats.py")))["summarize"]
        m9 = analyze(data, truncated=len(buf)>LIMIT, live_proc=True)
        print('M9_STATS=' + json.dumps(m9, separators=(',', ':')))
    context = re.search(r"(?m)^SHIO_M10_CONTEXT (renderer=(?:llvmpipe|softpipe|other) "
                        r"es=\d{1,2}\.\d{1,2} mesa=\d{1,3}\.\d{1,3}\.\d{1,3})$", data)
    if context:
        print("M10_CONTEXT="+context[1])
