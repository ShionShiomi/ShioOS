# SPDX-License-Identifier: MIT
"""Owner-selected private directory; bounded data operations, no executable input."""
import contextlib
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import platform
import pwd
import secrets
import stat
import unicodedata

MAX_BYTES = 12288
MAX_ENTRIES = 96
MAX_DEPTH = 6
MAX_NEW_FILES = 24
MAX_NEW_DIRS = 12
TEXT_KINDS = frozenset((".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".log"))
CPU = platform.machine()
NOCROSS, NOMAGIC, NOSYMLINK, BENEATH = 0x01, 0x02, 0x04, 0x08
FD_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
FD_PATH = os.O_PATH | os.O_CLOEXEC


class Issue(Exception):
    """Fixed category only; don't disclose host paths."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(value, code="denied"):
    if not value:
        raise Issue(code)


class OpenHow(ctypes.Structure):
    _fields_ = [(k, ctypes.c_uint64) for k in ("flags", "mode", "resolve")]


_LIB = ctypes.CDLL(None, use_errno=True)
_LIB.syscall.restype = ctypes.c_long


def beneath(fd, path, flags):
    # openat2 syscall number is 437 on the supported x86_64/aarch64 Linux targets.
    require(CPU in ("x86_64", "aarch64"), "unavailable")
    how = OpenHow(flags, 0, NOCROSS | NOMAGIC | NOSYMLINK | BENEATH)
    n = _LIB.syscall(ctypes.c_long(437), ctypes.c_int(fd), ctypes.c_char_p(os.fsencode(path)),
                     ctypes.byref(how), ctypes.c_size_t(ctypes.sizeof(how)))
    if n < 0:
        e = ctypes.get_errno()
        if e in (errno.ENOENT, errno.ENOTDIR):
            raise Issue("invalid")
        if e in (errno.ENOSYS, errno.EINVAL):
            raise Issue("unavailable")
        raise Issue("denied")
    return n


def comp(value):
    try:
        if type(value) is not str or not 1 <= len(value.encode()) <= 65:
            return False
    except UnicodeError:
        return False
    if unicodedata.normalize("NFC", value) != value or value[-1] in " .":
        return False
    return value[0].isalnum() and all(ch in " ._-" or unicodedata.category(ch)[0] in "LNM" for ch in value)


def relative(value, *, root_ok=False):
    if root_ok and value == "":
        return ()
    require(type(value) is str, "invalid")
    parts = value.split("/")
    require(1 <= len(parts) <= MAX_DEPTH and all(comp(p) for p in parts)
            and sum(len(p.encode()) for p in parts) + len(parts) - 1 <= 256, "invalid")
    return tuple(parts)


def text_file(parts):
    require(parts and Path(parts[-1]).suffix.lower() in TEXT_KINDS, "invalid")


def bytes_text(value):
    require(type(value) is str and len(value) <= MAX_BYTES and "\0" not in value, "invalid")
    try:
        raw = value.encode("utf-8")
    except UnicodeError:
        raise Issue("invalid") from None
    require(len(raw) <= MAX_BYTES, "quota")
    return raw


def fingerprint(s):
    return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def identity(s):
    return s.st_dev, s.st_ino


def scope(fd, uid, strict=False):
    s = os.fstat(fd)
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == uid and not s.st_mode & 0o022
            and (not strict or stat.S_IMODE(s.st_mode) == 0o700))
    return s


def open_root(raw, state, uid):
    # Owner chooses a dedicated, already existing private directory. Don't
    # accept home itself, a symlink anywhere, hidden dirs, or the broker state.
    require(type(raw) is str and 1 < len(raw) <= 1024 and "\0" not in raw, "invalid")
    path = Path(raw)
    require(path.is_absolute() and str(path) == raw and path.anchor == "/"
            and 2 <= len(path.parts) <= 18 and all(x != ".." and not x.startswith(".") for x in path.parts[1:]),
            "invalid")
    forbidden = (Path("/dev"), Path("/proc"), Path("/sys"), Path("/etc"), Path("/nix"),
                 Path("/run"), Path("/root"), state)
    home = Path(pwd.getpwuid(uid).pw_dir).resolve()
    require(path != home and path not in state.parents and not any(path == x or x in path.parents for x in forbidden))
    fd = os.open("/", FD_DIR)
    try:
        for c in path.parts[1:]:
            nxt = os.open(c, FD_DIR | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        s = scope(fd, uid, True)
        # Prove the kernel enforcement exists before exposing any operations.
        check = beneath(fd, ".", FD_DIR)
        try:
            require(identity(os.fstat(check)) == identity(s))
        finally:
            os.close(check)
        return fd, s
    except BaseException:
        os.close(fd)
        raise


class Workspace:
    def __init__(self, path, mode, state, uid, watch=False):
        require(mode in ("read", "create") and type(watch) is bool, "invalid")
        self.path, self.state, self.uid, self.mode, self.watch = path, state, uid, mode, watch
        self.fd, self.st = open_root(path, state, uid)
        self.files, self.dirs = 0, 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def check_live(self):
        fd, s = open_root(self.path, self.state, self.uid)
        try:
            require(identity(s) == identity(self.st))
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def directory(self, parts):
        self.check_live()
        fd = os.dup(self.fd)
        try:
            for c in parts:
                nxt = beneath(fd, c, FD_DIR)
                os.close(fd)
                fd = nxt
                scope(fd, self.uid)
            yield fd
        finally:
            os.close(fd)

    def check_directory(self, parts, fd):
        with self.directory(parts) as compare:
            require(identity(os.fstat(compare)) == identity(os.fstat(fd)))

    def info(self):
        self.check_live()
        return {"access": self.mode, "watch_allowed": self.watch, "limits": {
            "max_file_bytes": MAX_BYTES, "max_listing_entries_scanned": MAX_ENTRIES,
            "new_files_remaining": MAX_NEW_FILES - self.files, "new_directories_remaining": MAX_NEW_DIRS - self.dirs,
            "max_relative_depth": MAX_DEPTH, "overwrite_or_delete": False}}

    def listing(self, path):
        rows = []
        with self.directory(relative(path, root_ok=True)) as fd:
            # Avoid unbounded scandir/sort on an owner directory with many files.
            with os.scandir(fd) as entries:
                for i, item in enumerate(entries):
                    if i >= MAX_ENTRIES:
                        return {"entries": sorted(rows, key=lambda r: r["name"]), "complete": False}
                    if not comp(item.name):
                        continue
                    try:
                        # Classify through the same no-mount/no-symlink mechanism
                        # instead of trusting a d_type or apparent inode device.
                        no = beneath(fd, item.name, FD_PATH)
                        try:
                            s = os.fstat(no)
                        finally:
                            os.close(no)
                    except Issue:
                        continue
                    if s.st_uid != self.uid or s.st_mode & 0o022:
                        continue
                    if stat.S_ISDIR(s.st_mode):
                        rows.append({"name": item.name, "type": "directory", "modified_ns": s.st_mtime_ns})
                    elif (s.st_nlink == 1 and stat.S_ISREG(s.st_mode)
                          and Path(item.name).suffix.lower() in TEXT_KINDS):
                        rows.append({"name": item.name, "type": "text", "bytes": s.st_size,
                                     "within_read_limit": s.st_size <= MAX_BYTES, "modified_ns": s.st_mtime_ns})
        return {"entries": sorted(rows, key=lambda r: r["name"]), "complete": True}

    def read(self, path):
        parts = relative(path)
        text_file(parts)
        with self.directory(parts[:-1]) as directory:
            held = beneath(directory, parts[-1], FD_PATH)
            try:
                s = os.fstat(held)
                require(stat.S_ISREG(s.st_mode) and s.st_uid == self.uid and s.st_nlink == 1 and not s.st_mode & 0o022)
                require(s.st_size <= MAX_BYTES, "quota")
                # Read the already classified, pinned regular inode. No device,
                # FIFO or symlink from the caller can be opened for I/O here.
                fd = os.open(f"/proc/self/fd/{held}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                try:
                    require(fingerprint(os.fstat(fd)) == fingerprint(s), "conflict")
                    data = bytearray()
                    while len(data) <= MAX_BYTES:
                        chunk = os.read(fd, MAX_BYTES + 1 - len(data))
                        if not chunk:
                            break
                        data.extend(chunk)
                    require(len(data) == s.st_size <= MAX_BYTES and fingerprint(os.fstat(fd)) == fingerprint(s), "conflict")
                finally:
                    os.close(fd)
            finally:
                os.close(held)
            self.check_directory(parts[:-1], directory)
            current = beneath(directory, parts[-1], FD_PATH)
            try:
                require(fingerprint(os.fstat(current)) == fingerprint(s), "conflict")
            finally:
                os.close(current)
        require(b"\0" not in data, "invalid")
        try:
            contents = bytes(data).decode("utf-8")
        except UnicodeError:
            raise Issue("invalid") from None
        return {"path": path, "text": contents, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def create(self, path, text):
        require(self.mode == "create")
        require(self.files < MAX_NEW_FILES, "quota")
        parts = relative(path)
        text_file(parts)
        raw = bytes_text(text)
        with self.directory(parts[:-1]) as d:
            self.check_directory(parts[:-1], d)
            tmp = ".shio-tmp-" + secrets.token_hex(12)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=d)
            attempts_link = False
            committed = False
            try:
                view = memoryview(raw)
                while view:
                    count = os.write(fd, view)
                    if count <= 0:
                        raise OSError("zero write")
                    view = view[count:]
                os.fsync(fd)
                t = os.fstat(fd)
                named = os.stat(tmp, dir_fd=d, follow_symlinks=False)
                require(fingerprint(t) == fingerprint(named) and t.st_nlink == 1, "conflict")
                self.check_directory(parts[:-1], d)
                attempts_link = True
                try:
                    os.link(tmp, parts[-1], src_dir_fd=d, dst_dir_fd=d, follow_symlinks=False)
                except FileExistsError:
                    attempts_link = False
                    raise Issue("conflict") from None
                committed = True
                self.files += 1
            finally:
                os.close(fd)
                try:
                    os.unlink(tmp, dir_fd=d)
                except OSError as exc:
                    if committed or attempts_link:
                        raise Issue("outcome_unknown") from exc
                    raise
            try:
                os.fsync(d)
                self.check_directory(parts[:-1], d)
                obs = self.read(path)
                require(obs["sha256"] == hashlib.sha256(raw).hexdigest(), "outcome_unknown")
            except (OSError, Issue) as exc:
                raise Issue("outcome_unknown") from exc
        obs.pop("text")
        return {"created": True, **obs}

    def mkdir(self, path):
        require(self.mode == "create")
        require(self.dirs < MAX_NEW_DIRS, "quota")
        parts = relative(path)
        with self.directory(parts[:-1]) as fd:
            self.check_directory(parts[:-1], fd)
            try:
                os.mkdir(parts[-1], 0o700, dir_fd=fd)
            except FileExistsError:
                raise Issue("conflict") from None
            self.dirs += 1
            try:
                with self.directory(parts) as created:
                    scope(created, self.uid, True)
                os.fsync(fd)
                self.check_directory(parts[:-1], fd)
            except (OSError, Issue) as exc:
                raise Issue("outcome_unknown") from exc
        return {"path": path, "created": True, "type": "directory"}
