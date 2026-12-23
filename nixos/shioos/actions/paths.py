"""Private Linux user state and process-lifetime single-writer lease."""
import contextlib
import ctypes
import fcntl
import os
import pwd
import stat
from pathlib import Path

DFLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW


class Boundary(ValueError):
    pass


def require(ok, reason="unsafe_state"):
    if not ok:
        raise Boundary(reason)


def ordinary(uid):
    require(type(uid) is int and 0 < uid < 2**32 - 1 and os.getresuid() == (uid, uid, uid)
            and len(set(os.getresgid())) == 1, "wrong_identity")
    data = dict(x.split(":", 1) for x in Path("/proc/self/status").read_text().splitlines() if ":" in x)
    require(all(int(data[k].strip(), 16) == 0 for k in ("CapInh", "CapEff", "CapPrm", "CapAmb")), "privileged_process")
    # Reduces this process' privileges for its lifetime. There is no elevation helper.
    lib = ctypes.CDLL(None)
    require(lib.prctl(38, 1, 0, 0, 0) == 0 and lib.prctl(39, 0, 0, 0, 0) == 1,
            "cannot_set_no_new_privileges")


def private_root(uid):
    ordinary(uid)
    raw = os.environ.get("XDG_STATE_HOME") or str(Path(pwd.getpwuid(uid).pw_dir) / ".local/state")
    base = Path(raw)
    require(base.is_absolute() and len(base.parts) > 1 and base.parts[0] == "/" and ".." not in base.parts)
    fd = os.open("/", DFLAGS)
    try:
        for name in (*base.parts[1:], "shio-actions"):
            try:
                nxt = os.open(name, DFLAGS, dir_fd=fd)
            except FileNotFoundError:
                parent = os.fstat(fd)
                require(parent.st_uid == uid and not parent.st_mode & 0o022)
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                nxt = os.open(name, DFLAGS, dir_fd=fd)
            os.close(fd)
            fd = nxt
        end = os.fstat(fd)
        require(end.st_uid == uid and stat.S_IMODE(end.st_mode) == 0o700)
        # Reject a writable/unowned XDG base even when the child already existed.
        parentfd = os.open("..", DFLAGS, dir_fd=fd)
        try:
            st = os.fstat(parentfd)
            require(st.st_uid == uid and not st.st_mode & 0o022)
        finally:
            os.close(parentfd)
    finally:
        os.close(fd)
    return base / "shio-actions"


@contextlib.contextmanager
def exclusive(root):
    uid = os.getuid()
    parent = os.open(root, DFLAGS)
    fd = None
    try:
        pstat = os.fstat(parent)
        require(pstat.st_uid == uid and stat.S_IMODE(pstat.st_mode) == 0o700)
        fd = os.open(".session-lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW |
                     os.O_NONBLOCK, 0o600, dir_fd=parent)
        f = os.fstat(fd)
        require(stat.S_ISREG(f.st_mode) and f.st_uid == uid and f.st_nlink == 1 and f.st_size == 0
                and stat.S_IMODE(f.st_mode) == 0o600 and f.st_dev == pstat.st_dev)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Boundary("session_in_use") from None
        now = os.stat(".session-lock", dir_fd=parent, follow_symlinks=False)
        require((now.st_dev, now.st_ino) == (f.st_dev, f.st_ino))
        yield
    finally:
        if fd is not None:
            os.close(fd)
        os.close(parent)
