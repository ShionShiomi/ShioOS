"""ShioOS read-only local assistant tools. stdio only. Python >=3.8, stdlib only."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

VERSION = "0.2.0"
PROTOCOL = "2025-11-25"
MAX_FRAME = 65536
ROLES = {"system": "multi-user.target", "graphics": "graphical.target",
         "display": "display-manager.service", "sessions": "systemd-logind.service",
         "network": "NetworkManager.service"}
EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
ROLE_INPUT = {"type": "object", "properties": {"role": {"type": "string", "enum": sorted(ROLES)}},
              "required": ["role"], "additionalProperties": False}
DEFS = [
    ("shio_system_summary", "Current Linux view: OS ID, architecture, kernel and available memory; no host identity.", EMPTY),
    ("shio_service_status", "Read systemd state for one predefined role. Missing data is unknown, not inactive.", ROLE_INPUT),
    ("shio_desktop_evidence", "Read graphics target, display manager and DRM connector counts. Not a screen/session test.", EMPTY),
]
INFO = {"name": "shioctl", "version": VERSION}
YLP_KINDS = ("touch", "sensors", "usb")
YLP_NAME = "shio_ylp_readiness"
YLP_SCOPE = "ylp-w00-fixed-sysfs"
YLP_DEF = (
    YLP_NAME,
    "Read one passive YLP-W00 sysfs scope. Does not demonstrate end-to-end hardware operation.",
    {"type": "object", "properties": {"kind": {"type": "string", "enum": list(YLP_KINDS)}},
     "required": ["kind"], "additionalProperties": False},
)


def readiness_helper():
    p = Path(__file__).resolve().with_name("ylp_readiness.py")
    return p if p.is_file() else None


def readiness(helper, kind):
    unknown = {"scope": YLP_SCOPE, "kind": kind, "observation": "unavailable",
               "proves_end_to_end": False}
    try:
        cmd = [sys.executable, "-IB", str(helper), kind]
        reply = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=2.5, check=False,
                               env={"LC_ALL": "C"})
        if reply.returncode != 0 or len(reply.stdout) > 4096:
            return unknown
        value = json.loads(reply.stdout)
        if (not isinstance(value, dict) or value.get("scope") != YLP_SCOPE
                or value.get("kind") != kind or value.get("proves_end_to_end") is not False):
            return unknown
        return value
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return unknown



def dump(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def read_fixed(path, cap=16384):
    """Private helper; paths are chosen exclusively by the application."""
    try:
        with open(path, "rb") as f:
            data = f.read(cap + 1)
        return None if len(data) > cap else data.decode("ascii", errors="replace")
    except OSError:
        return None


def os_id(text):
    out = {"id": None, "version_id": None}
    for line in (text or "").splitlines():
        key, sep, v = line.partition("=")
        if key not in ("ID", "VERSION_ID") or not sep:
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] in "\"'" and v[-1] == v[0]:
            v = v[1:-1]
        if re.fullmatch(r"[a-zA-Z0-9._-]{1,40}", v):
            out[key.lower()] = v
    return out


def memory(text):
    values = {}
    for line in (text or "").splitlines():
        m = re.fullmatch(r"(MemTotal|MemAvailable):\s*(\d{1,16})\s+kB\s*", line)
        if m:
            values[m[1]] = int(m[2]) * 1024
    total, avail = values.get("MemTotal"), values.get("MemAvailable")
    if total == 0 or (avail is not None and total is not None and avail > total):
        avail = None
    return {"total_bytes": total, "available_bytes": avail}


def system_summary():
    text = read_fixed("/etc/os-release")
    osinfo = os_id(text if text is not None else read_fixed("/usr/lib/os-release"))
    mach = platform.machine().lower()
    arch = mach if mach in {"aarch64", "arm64", "armv7l", "x86_64", "amd64", "i686", "riscv64"} else "other"
    # Report numeric version only; avoid custom build identifiers.
    kernel = re.match(r"^(\d{1,4}\.\d{1,4}(?:\.\d{1,4})?)(?:[.\-+]|$)", platform.release())
    raw = read_fixed("/proc/uptime", 256)
    up = re.match(r"^(\d{1,14})(?:\.\d+)?\s", raw or "")
    return {"scope": "current-linux-view", "os": osinfo, "architecture": arch,
            "kernel_version": kernel[1] if kernel else None,
            "uptime_seconds": int(up[1]) if up else None,
            "memory": memory(read_fixed("/proc/meminfo"))}


def parse_unit(code, stdout):
    props = {}
    for line in stdout.splitlines():
        key, _, val = line.partition("=")
        if key in {"LoadState", "ActiveState"}:
            if key in props:
                return {"load": "unknown", "active": "unknown"}
            props[key] = val
    load = props.get("LoadState")
    act = props.get("ActiveState")
    known_load = {"loaded", "masked", "not-found", "bad-setting", "error", "merged", "stub"}
    known_active = {"active", "inactive", "activating", "deactivating", "failed", "reloading",
                    "maintenance", "refreshing"}
    if load == "not-found":
        return {"load": "not-found", "active": None}
    if code != 0:
        return {"load": "unknown", "active": "unknown"}
    return {"load": load if load in known_load else "unknown", "active": act if act in known_active else "unknown"}


def service(role):
    unit = ROLES[role]  # key validated before reaching here
    unknown = {"role": role, "unit": unit, "load": "unknown", "active": "unknown"}
    if not Path("/run/systemd/system").is_dir():
        return dict(unknown, probe="no-system-manager")
    exe = next((p for p in ("/run/current-system/sw/bin/systemctl", "/usr/bin/systemctl", "/bin/systemctl")
                if os.path.isfile(p) and os.access(p, os.X_OK)), None)
    if not exe:
        return dict(unknown, probe="no-systemctl")
    try:
        r = subprocess.run([exe, "--system", "--no-ask-password", "--no-pager", "show",
                            "--property=LoadState", "--property=ActiveState", "--", unit],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=1.5, check=False, env={"LC_ALL": "C", "SYSTEMD_COLORS": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return dict(unknown, probe="unavailable")
    parsed = parse_unit(r.returncode, r.stdout[:2048].decode("ascii", "replace"))
    return {**unknown, **parsed, "probe": "unavailable" if parsed["load"] == "unknown" else "observed"}


def drm():
    root = Path("/sys/class/drm")
    try:
        # Connector status is an enum. Never read EDID, paths supplied by a caller or display contents.
        paths = sorted(p for p in root.iterdir() if re.fullmatch(r"card[0-9]+-[A-Za-z0-9-]+", p.name))
    except OSError:
        return {"probe": "unavailable", "readable": None, "connected": None, "unknown": None}
    if len(paths) > 64:
        return {"probe": "limit-exceeded", "readable": None, "connected": None, "unknown": None}
    status = [(read_fixed(p / "status", 40) or "").strip() for p in paths]
    return {"probe": "observed", "readable": sum(x in ("connected", "disconnected", "unknown") for x in status),
            "connected": sum(x == "connected" for x in status),
            "unknown": sum(x not in ("connected", "disconnected") for x in status)}


def desktop():
    return {"graphics_target": service("graphics"), "display_manager": service("display"),
            "drm_connectors": drm(), "proves_rendering_or_touch": False}


class Fault(Exception):
    def __init__(self, number, message):
        self.number, self.msg = number, message


def invalid():
    raise Fault(-32602, "Invalid params")


def invoke(name, args, helper=None):
    if not isinstance(args, dict):
        invalid()
    if name == YLP_NAME and helper is not None:
        if set(args) != {"kind"} or args["kind"] not in YLP_KINDS:
            invalid()
        return readiness(helper, args["kind"])
    if name == "shio_service_status":
        role = args.get("role")
        if set(args) != {"role"} or not isinstance(role, str) or role not in ROLES:
            invalid()
        return service(role)
    if name not in {"shio_system_summary", "shio_desktop_evidence"}:
        raise Fault(-32602, "Unknown tool")
    if args:
        invalid()
    return system_summary() if name == "shio_system_summary" else desktop()


def schema_list(helper=None):
    return [{"name": key, "description": desc, "inputSchema": schema, "annotations": {
                "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}}
            for key, desc, schema in [*DEFS, *([] if helper is None else [YLP_DEF])]]


def fail(i, code, message):
    return {"jsonrpc": "2.0", "id": i, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, helper=None):
        self.state = "new"
        self.helper = helper

    def handle(self, req):
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            return fail(None, -32600, "Invalid request")
        m = req["method"]
        if "id" not in req:
            if m == "notifications/initialized" and self.state == "pending":
                self.state = "ready"
            return None
        i = req["id"]
        if type(i) not in (int, str):
            return fail(None, -32600, "Invalid request ID")
        if isinstance(i, str) and (len(i) > 256 or not i.isprintable()):
            return fail(None, -32600, "Invalid request ID")
        p = req.get("params", {})
        try:
            if not isinstance(p, dict): invalid()
            if m == "initialize":
                if self.state != "new":
                    raise Fault(-32600, "Already initialized")
                ci = p.get("clientInfo")
                if not (isinstance(p.get("protocolVersion"), str) and isinstance(p.get("capabilities"), dict)
                        and isinstance(ci, dict) and isinstance(ci.get("name"), str) and isinstance(ci.get("version"), str)):
                    invalid()
                result = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": INFO, "instructions": "Read-only Linux observations; unknown means no evidence."}
                self.state = "pending"
            elif m == "ping":
                result = {}
            elif m not in {"tools/list", "tools/call"}:
                raise Fault(-32601, "Method not found")
            elif self.state != "ready":
                raise Fault(-32002, "Server not initialized")
            elif m == "tools/list":
                if set(p) - {"_meta"}: invalid()
                result = {"tools": schema_list(self.helper)}
            else:
                if set(p) - {"name", "arguments", "_meta"} or not isinstance(p.get("name"), str): invalid()
                out = invoke(p["name"], p.get("arguments", {}), self.helper)
                result = {"content": [{"type": "text", "text": dump(out)}], "structuredContent": out, "isError": False}
            return {"jsonrpc": "2.0", "id": i, "result": result}
        except Fault as exc:
            return fail(i, exc.number, exc.msg)
        except (ValueError, OSError, RuntimeError):
            return fail(i, -32603, "Probe unavailable")


def distinct(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def reject_constant(_):
    raise ValueError("not standard JSON")


def bounded_depth(data):
    level = 0
    quoted = escaped = False
    for b in data:
        if quoted:
            if escaped: escaped = False
            elif b == 92: escaped = True
            elif b == 34: quoted = False
        elif b == 34: quoted = True
        elif b in (91, 123):
            level += 1
            if level > 32:
                raise ValueError("maximum nesting exceeded")
        elif b in (93, 125):
            level -= 1
            if level < 0:
                raise ValueError("unmatched closing delimiter")


def serve(inp, out, helper=None):
    srv = Server(helper)
    while True:
        raw = inp.readline(MAX_FRAME + 1)
        if not raw:
            break
        if len(raw) > MAX_FRAME:
            # No unbounded buffer or accidental interpretation of a frame tail.
            while raw and not raw.endswith(b"\n"):
                raw = inp.readline(MAX_FRAME + 1)
            msg = fail(None, -32700, "Message too large")
        else:
            try:
                bounded_depth(raw)
                obj = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct, parse_constant=reject_constant)
                msg = srv.handle(obj)
            except (UnicodeError, ValueError, RecursionError):
                msg = fail(None, -32700, "Parse error")
        if msg is not None:
            out.write((dump(msg) + "\n").encode("ascii"))
            out.flush()


def main(argv):
    helper = readiness_helper()
    if argv == ["mcp"]:
        try:
            serve(sys.stdin.buffer, sys.stdout.buffer, helper)
        except BrokenPipeError:
            return 0
        return 0
    try:
        if argv == ["tools"]: result = schema_list(helper)
        elif len(argv) == 2 and argv[0] == "readiness" and helper is not None:
            result = invoke(YLP_NAME, {"kind": argv[1]}, helper)
        elif argv == ["summary"]: result = invoke("shio_system_summary", {})
        elif argv == ["desktop"]: result = invoke("shio_desktop_evidence", {})
        elif len(argv) == 2 and argv[0] == "service": result = invoke("shio_service_status", {"role": argv[1]})
        else:
            extra = "|readiness touch|sensors|usb" if helper is not None else ""
            print("usage: shioctl {mcp|tools|summary|desktop|service ROLE" + extra + "}", file=sys.stderr)
            return 2
    except Fault as exc:
        print(exc.msg, file=sys.stderr)
        return 2
    print(dump(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
