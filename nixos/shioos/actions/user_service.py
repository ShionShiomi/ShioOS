"""Read-only observation of one fixed-name local user unit.

A unit name/state is not proof of package identity: same-UID configuration can
override the installed unit. Start/stop are deliberately unavailable until a
stronger definition/command provenance check is implemented. No device, arbitrary
unit, executable, environment, shell or system-manager operation is exposed.
"""
import os
from pathlib import Path
import re
import selectors
import socket
import stat
import struct
import subprocess
import time


UNIT = "shio-notes-index.service"
VERBS = frozenset(("start", "status", "stop"))
_PROPERTIES = ("Id", "LoadState", "ActiveState", "SubState", "Transient")
_FLAGS = ("--user", "--no-ask-password", "--no-pager")
_STATE_WORD = re.compile(r"[a-z][a-z0-9-]{0,40}\Z", re.ASCII)
_ACTIVE_STATES = {"active", "inactive", "failed", "activating", "deactivating",
                  "reloading", "maintenance", "refreshing"}
_MAX_OUTPUT = 8192
_TIMEOUT = 3.0


class _Issue(Exception):
    """Internal fixed-reason error. No untrusted output is returned to callers."""
    def __init__(self, outcome, reason):
        self.outcome, self.reason = outcome, reason


def _protect_uid(uid):
    if (type(uid) != int or uid <= 0 or uid >= 2**32 - 1
            or os.getresuid() != (uid, uid, uid)
            or len(set(os.getresgid())) != 1 or os.getgid() == 0):
        raise _Issue("unavailable", "own_normal_uid_required")
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            lines = f.read(65536).splitlines()
        attrs = dict(x.split(":", 1) for x in lines if ":" in x)
        for key in ("CapInh", "CapPrm", "CapEff", "CapAmb"):
            if not re.fullmatch(r"[0-9a-fA-F]{16}", attrs[key].strip()) or int(attrs[key], 16):
                raise _Issue("unavailable", "capability_free_required")
        if attrs["NoNewPrivs"].strip() != "1":
            raise _Issue("unavailable", "no_new_privileges_required")
    except (OSError, UnicodeError, KeyError, ValueError):
        raise _Issue("unavailable", "cannot_verify_caller_privileges")


def _trusted_parent(path, st):
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0:
        return False
    writable = st.st_mode & 0o022
    if not writable:
        return True
    # NixOS stage-2 initializes the exact store root as 01775 root:nixbld.
    # Its sticky bit prevents other group members from replacing root-owned
    # output entries. No writable exception applies to any selected output
    # entry, descendant, other directory, or a world-writable store root.
    return (path == Path("/nix/store") and writable == 0o020
            and bool(st.st_mode & stat.S_ISVTX))


def _trusted_executable(path):
    try:
        p = Path(path)
        if (not p.is_absolute() or p.resolve(strict=True) != p
                or p.name != "systemctl"):
            raise _Issue("unavailable", "trusted_executable_required")
        for component in reversed(p.parents):
            st = component.lstat()
            if not _trusted_parent(component, st):
                raise _Issue("unavailable", "trusted_executable_required")
        st = p.lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != 0
                or st.st_mode & 0o6022 or not st.st_mode & 0o111):
            raise _Issue("unavailable", "trusted_executable_required")
    except (OSError, TypeError, ValueError, RuntimeError):
        raise _Issue("unavailable", "trusted_executable_required")


def _check_local_bus(uid):
    runtime = Path("/run/user") / str(uid)
    path = runtime / "bus"
    try:
        # Absence is a genuine availability failure, not a successful stop.
        bus = path.lstat()
        for parent in (Path("/run"), Path("/run/user")):
            st = parent.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
                raise _Issue("unavailable", "unsafe_user_bus_path")
        st = runtime.lstat()
        if (not stat.S_ISDIR(st.st_mode) or st.st_uid != uid
                or stat.S_IMODE(st.st_mode) != 0o700):
            raise _Issue("unavailable", "unsafe_runtime_directory")
        # The private directory controls reachability; a typical user bus may
        # have rw bits for group/world. Never accept a symlink or non-socket.
        if not stat.S_ISSOCK(bus.st_mode) or bus.st_uid != uid:
            raise _Issue("unavailable", "unsafe_user_bus_socket")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            s.connect(str(path))
            _, peer_uid, _ = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET,
                                                            socket.SO_PEERCRED, 12))
            if peer_uid != uid:
                raise _Issue("unavailable", "foreign_user_bus_peer")
        again = path.lstat()
        runtime_again = runtime.lstat()
        if ((again.st_dev, again.st_ino, again.st_mode, again.st_uid) !=
                (bus.st_dev, bus.st_ino, bus.st_mode, bus.st_uid)
                or (runtime_again.st_dev, runtime_again.st_ino,
                    runtime_again.st_mode, runtime_again.st_uid) !=
                (st.st_dev, st.st_ino, st.st_mode, st.st_uid)):
            raise _Issue("unavailable", "user_bus_path_changed")
    except FileNotFoundError:
        raise _Issue("unavailable", "own_user_bus_missing")
    except OSError:
        raise _Issue("unavailable", "own_user_bus_unreachable")


def _bounded(args, env):
    """Bound both elapsed time and aggregate pipe bytes; never expose stderr."""
    deadline = time.monotonic() + _TIMEOUT
    buffers = [bytearray(), bytearray()]
    try:
        proc = subprocess.Popen(args, shell=False, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, cwd="/", close_fds=True,
                                start_new_session=True)
    except (OSError, ValueError):
        raise _Issue("unavailable", "systemctl_unavailable")
    try:
        with selectors.DefaultSelector() as sel:
            for i, stream in enumerate((proc.stdout, proc.stderr)):
                os.set_blocking(stream.fileno(), False)
                sel.register(stream, selectors.EVENT_READ, i)
            while sel.get_map():
                remain = deadline - time.monotonic()
                if remain <= 0:
                    raise _Issue("unknown", "command_timeout")
                ready = sel.select(remain)
                if not ready:
                    raise _Issue("unknown", "command_timeout")
                for key, _ in ready:
                    block = os.read(key.fd, min(4096, _MAX_OUTPUT + 1))
                    if not block:
                        sel.unregister(key.fileobj)
                        continue
                    buffers[key.data].extend(block)
                    if sum(map(len, buffers)) > _MAX_OUTPUT:
                        raise _Issue("unknown", "output_limit")
        remain = deadline - time.monotonic()
        if remain <= 0:
            raise _Issue("unknown", "command_timeout")
        return proc.wait(timeout=remain), bytes(buffers[0])
    except subprocess.TimeoutExpired:
        raise _Issue("unknown", "command_timeout")
    except OSError:
        raise _Issue("unknown", "command_io_error")
    finally:
        # Only kill the systemctl child we created; never a service or caller PID.
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=0.4)
            except subprocess.TimeoutExpired:
                pass
        proc.stdout.close()
        proc.stderr.close()


class UserService:
    def __init__(self, systemctl_path: str, uid: int):
        # The Python configurator (not a model-facing argument) supplies the
        # package's actual trusted canonical systemctl file.
        self._path = os.fspath(systemctl_path)
        self._uid = uid

    def _check(self):
        _protect_uid(self._uid)
        _check_local_bus(self._uid)
        _trusted_executable(self._path)

    def _command(self, args):
        self._check()
        # Intentionally omit XDG_RUNTIME_DIR, which otherwise directs systemctl
        # to systemd/private ahead of the user bus in current systemd versions.
        # No inherited env means no injected address, host, PATH, loader,
        # manager or pager override.
        env = {"LC_ALL": "C", "LANG": "C", "PATH": "/nonexistent",
               "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{self._uid}/bus"}
        return _bounded([self._path, *_FLAGS, *args], env)

    def _status(self):
        rc, data = self._command(["show", *("--property=" + x for x in _PROPERTIES),
                                  "--", UNIT])
        if rc != 0:
            raise _Issue("unavailable", "user_unit_status_unavailable")
        try:
            result = {}
            for line in data.decode("ascii", errors="strict").splitlines():
                key, value = line.split("=", 1)
                if key not in _PROPERTIES or key in result:
                    raise ValueError()
                result[key] = value
            if set(result) != set(_PROPERTIES):
                raise ValueError()
            if (result["Id"] != UNIT or result["Transient"] != "no"
                    or any(not _STATE_WORD.fullmatch(result[x])
                           for x in ("LoadState", "ActiveState", "SubState"))):
                raise ValueError()
        except (UnicodeDecodeError, ValueError):
            raise _Issue("unknown", "malformed_or_unexpected_unit_readback")
        if result["LoadState"] != "loaded":
            raise _Issue("unavailable", "fixed_unit_not_loaded")
        if result["ActiveState"] not in _ACTIVE_STATES:
            raise _Issue("unknown", "unrecognized_active_state")
        return {"load_state": result["LoadState"], "active_state": result["ActiveState"],
                "sub_state": result["SubState"]}

    def act(self, verb: str) -> dict:
        valid = type(verb) is str and verb in VERBS
        out = {"verb": verb if valid else None, "unit": UNIT,
               "outcome": "invalid", "observed": None, "changed": None,
               "reason": "unsupported_verb", "provenance_verified": False}
        if not valid:
            return out
        if verb != "status":
            # Do not query the user bus or call systemctl on denied mutation.
            # Neither a nontransient fixed Id nor ActiveState identifies
            # the installed ExecStart, fragment, or possible drop-ins.
            out.update(outcome="denied", changed=False,
                       reason="unit_provenance_unverified", effect_not_started=True)
            return out
        try:
            out.update(observed=self._status(), changed=False,
                       outcome="ok", reason="named_unit_status_observed")
        except _Issue as e:
            out.update(outcome=e.outcome, changed=None, reason=e.reason)
        return out
