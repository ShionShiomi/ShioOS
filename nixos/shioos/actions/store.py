#!/usr/bin/env python3
"""Private bounded plain-text notebook; Linux, Python stdlib; no network/commands."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time

MAX_NOTES = 32
MAX_NOTE_BYTES = 8192
MAX_TOTAL_BYTES = 131072
MAX_AUDIT_RECORDS = 128
MAX_AUDIT_PER_MINUTE = 120
MAX_AUDIT_BYTES = 32768
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}[.](?:txt|md)",re.ASCII)
SHA = re.compile(r"[0-9a-f]{64}", re.ASCII)
ACTIONS = frozenset({
    "write","read","list","run","app.start","app.stop","app.status",
    "create","edit","index","get","put","notebook.list","notebook.read",
    "notebook.create","notebook.edit",
    "workspace.info","workspace.list","workspace.read","workspace.create","workspace.mkdir",
    "workspace.task","workspace.watch.start","workspace.watch.status","workspace.watch.stop",
})
POST = frozenset({"ok","denied","error","conflict","invalid","quota","unavailable"})
LOCK = ".lock"
LOG = ".audit.json"
DIRFLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
READFLAGS = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK

class StoreError(Exception):
    """Only fixed reason categories are allowed in errors crossing the adapter."""
    def __init__(self, code):
        self.code=code
        super().__init__(code)

def need(condition, code):
    if not condition:
        raise StoreError(code)

def ordinary():
    need(os.getuid()!=0 and os.getuid()==os.geteuid() and os.getgid()==os.getegid(),"denied")
    try:
        s=Path("/proc/self/status").read_text().splitlines()
        cap={line.partition(":")[0]:int(line.partition(":")[2].strip(),16)
             for line in s if line.startswith(("CapEff:","CapPrm:","CapAmb:"))}
        need(set(cap)=={"CapEff","CapPrm","CapAmb"} and all(v==0 for v in cap.values()),"denied")
    except (ValueError,OSError,UnicodeError):
        raise StoreError("denied") from None

def name_ok(name):
    need(type(name)is str and NAME.fullmatch(name) is not None,"invalid")
    return name

def text_ok(text):
    need(type(text)is str,"invalid")
    need(len(text)<=MAX_NOTE_BYTES,"quota")
    # Disallow control bytes other than linefeeds/tabs; no binary or terminal escape.
    need(all(c in "\n\t" or (c.isprintable() or c in "\u200d\u200c") for c in text),"invalid")
    try:
        b=text.encode("utf-8",errors="strict")
    except UnicodeError:
        raise StoreError("invalid") from None
    need(len(b)<=MAX_NOTE_BYTES,"quota")
    return b

def sha(b):
    return hashlib.sha256(b).hexdigest()

def check_dir(st, uid):
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==uid and stat.S_IMODE(st.st_mode)==0o700,"denied")

def check_file(st, uid, dev, maxsize):
    need(stat.S_ISREG(st.st_mode) and st.st_uid==uid and st.st_dev==dev and st.st_nlink==1
         and stat.S_IMODE(st.st_mode)==0o600 and st.st_size<=maxsize,"denied")

REVIEWED = "reviewed_unknown"

def tokens(action,phase,outcome,allow_reviewed=False):
    need(type(action)is str and action in ACTIONS and type(phase)is str and type(outcome)is str and
         ((phase=="pre" and outcome=="pending") or (phase=="post" and (outcome in POST or (allow_reviewed and outcome==REVIEWED)))),"invalid")

def no_dup(pairs):
    d={}
    for k,v in pairs:
        need(k not in d,"unavailable");d[k]=v
    return d

class Store:
    """Trusted adapter supplies absolute dedicated path; only this flat dir is accessed.
    Audit must wrap calls at the adapter; methods are not product entry points.
    """
    def __init__(self,state_dir:Path):
        ordinary()
        self._mutex=threading.RLock()
        self._fd=None;self._lockfd=None;self._parentfd=None
        self._uid=os.getuid()
        try:p=Path(state_dir)
        except (TypeError,ValueError):raise StoreError("invalid") from None
        need(p.is_absolute() and len(p.parts)>=3 and p.parts[0]=="/" and ".." not in p.parts,"invalid")
        parent=None
        try:
            parent=os.open("/",DIRFLAGS)
            for piece in p.parts[1:-1]:
                fd=os.open(piece,DIRFLAGS,dir_fd=parent);os.close(parent);parent=fd
            check_dir(os.fstat(parent),self._uid)
            try:
                os.mkdir(p.name,0o700,dir_fd=parent)
                os.fsync(parent)
            except FileExistsError:
                pass
            self._fd=os.open(p.name,DIRFLAGS,dir_fd=parent)
            self._parentfd=os.dup(parent);self._dirname=p.name
            st=os.fstat(self._fd);check_dir(st,self._uid);self._dev=st.st_dev
            need(st.st_dev==os.fstat(parent).st_dev,"denied")
            try:
                self._lockfd=os.open(LOCK,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=self._fd)
                os.fsync(self._fd)
            except FileExistsError:
                self._lockfd=self._safe_open(LOCK,0)
            check_file(os.fstat(self._lockfd),self._uid,self._dev,0)
            with self._guard():
                self._snapshot()
                # Validate audit if present, but pending state is surfaced by next audit pre.
                self._load_audit()
        except StoreError:
            self.close()
            raise
        except (OSError,ValueError,TypeError):
            self.close()
            raise StoreError("unavailable") from None
        finally:
            if parent is not None:os.close(parent)

    def close(self):
        with self._mutex:
            if self._lockfd is not None:os.close(self._lockfd);self._lockfd=None
            if self._fd is not None:os.close(self._fd);self._fd=None
            if self._parentfd is not None:os.close(self._parentfd);self._parentfd=None

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def _stat(self,name):
        return os.stat(name,dir_fd=self._fd,follow_symlinks=False)

    def _safe_open(self,name,maxsize):
        before=self._stat(name)
        check_file(before,self._uid,self._dev,maxsize)
        fd=os.open(name,READFLAGS,dir_fd=self._fd)
        try:
            after=os.fstat(fd);check_file(after,self._uid,self._dev,maxsize)
            need((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino),"denied")
            return fd
        except BaseException:
            os.close(fd);raise

    def _read(self,name,maxsize):
        fd=self._safe_open(name,maxsize)
        try:
            with os.fdopen(fd,"rb",closefd=False) as f:
                before=os.fstat(fd)
                b=f.read(maxsize+1)
                after=os.fstat(fd)
                check_file(after,self._uid,self._dev,maxsize)
                need(len(b)<=maxsize and before.st_size==after.st_size==len(b)
                     and before.st_mtime_ns==after.st_mtime_ns and before.st_ctime_ns==after.st_ctime_ns,"denied")
                current=self._stat(name)
                need((current.st_ino,current.st_dev)==(after.st_ino,after.st_dev),"denied")
                return b
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def _guard(self):
        with self._mutex:
            ordinary()
            need(self._fd is not None and self._lockfd is not None,"unavailable")
            try:
                current=os.fstat(self._fd);check_dir(current,self._uid)
                check_dir(os.fstat(self._parentfd),self._uid)
                named=os.stat(self._dirname,dir_fd=self._parentfd,follow_symlinks=False)
                check_dir(named,self._uid)
                need((current.st_dev,current.st_ino)==(named.st_dev,named.st_ino),"denied")
                # A short monotonic deadline lets the index reader finish without
                # retrying any notebook/audit operation after acquiring the lock.
                deadline=time.monotonic()+0.20
                while True:
                    try:
                        fcntl.flock(self._lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        remaining=deadline-time.monotonic()
                        need(remaining>0,"unavailable")
                        time.sleep(min(0.01,remaining))
                        need(time.monotonic()<deadline,"unavailable")
                try:
                    lf=os.fstat(self._lockfd);namef=self._stat(LOCK)
                    check_file(lf,self._uid,self._dev,0)
                    check_file(namef,self._uid,self._dev,0)
                    need((lf.st_ino,lf.st_dev)==(namef.st_ino,namef.st_dev),"denied")
                    yield
                finally:
                    fcntl.flock(self._lockfd,fcntl.LOCK_UN)
            except StoreError:raise
            except (OSError,UnicodeError,ValueError,OverflowError):
                raise StoreError("unavailable") from None

    def _snapshot(self):
        files={}
        # Directory entries cannot grow because unknown entries cause denial; scandir
        # rather than listdir means an externally populated flat dir stays bounded.
        with os.scandir(self._fd) as entries:
            for e in entries:
                n=e.name
                if n==LOCK:
                    check_file(e.stat(follow_symlinks=False),self._uid,self._dev,0);continue
                if n==LOG:
                    check_file(e.stat(follow_symlinks=False),self._uid,self._dev,MAX_AUDIT_BYTES);continue
                need(NAME.fullmatch(n) is not None,"denied")
                need(len(files)<MAX_NOTES,"quota")
                b=self._read(n,MAX_NOTE_BYTES)
                text_ok(b.decode("utf-8",errors="strict"))
                files[n]=b
        need(sum(map(len,files.values()))<=MAX_TOTAL_BYTES,"quota")
        return files

    def _atomic(self,name,b,create=False):
        # Own temporary file, always same private dir. No following links. If a
        # crash leaves an unknown temp, future operation fails closed.
        temp="._tmp-"+secrets.token_hex(16)
        fd=None
        owns=False
        try:
            fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=self._fd)
            owns=True
            check_file(os.fstat(fd),self._uid,self._dev,len(b))
            with os.fdopen(fd,"wb",closefd=False) as f:
                f.write(b);f.flush();os.fsync(fd)
            check_file(os.fstat(fd),self._uid,self._dev,len(b))
            here=self._stat(temp);opened=os.fstat(fd)
            need((here.st_ino,here.st_dev)==(opened.st_ino,opened.st_dev),"denied")
            if create:
                try:
                    os.link(temp,name,src_dir_fd=self._fd,dst_dir_fd=self._fd,follow_symlinks=False)
                except FileExistsError:raise StoreError("conflict") from None
                os.unlink(temp,dir_fd=self._fd);owns=False
            else:
                os.replace(temp,name,src_dir_fd=self._fd,dst_dir_fd=self._fd);owns=False
            os.fsync(self._fd)
        finally:
            if fd is not None:os.close(fd)
            if owns:
                os.unlink(temp,dir_fd=self._fd)

    def put(self,name:str,text:str,expected:str|None)->dict:
        name_ok(name);b=text_ok(text)
        need(expected is None or (type(expected)is str and SHA.fullmatch(expected)),"invalid")
        with self._guard():
            files=self._snapshot();old=files.get(name)
            if expected is None:
                need(old is None,"conflict");need(len(files)<MAX_NOTES,"quota")
            else:
                need(old is not None and sha(old)==expected,"conflict")
            need(sum(map(len,files.values()))-len(old or b"")+len(b)<=MAX_TOTAL_BYTES,"quota")
            # Even if the owner independently modifies state outside this service,
            # no external link is followed during writes.
            self._atomic(name,b,create=expected is None)
            return {"name":name,"text":text,"sha256":sha(b)}

    def get(self,name:str)->dict:
        name_ok(name)
        with self._guard():
            files=self._snapshot()
            need(name in files,"invalid")
            b=files[name]
            return {"name":name,"text":b.decode("utf-8"),"sha256":sha(b)}

    def index(self)->list:
        with self._guard():
            files=self._snapshot()
            return [{"name":n,"sha256":sha(files[n]),"bytes":len(files[n])} for n in sorted(files)]

    def _load_audit(self):
        try:b=self._read(LOG,MAX_AUDIT_BYTES)
        except FileNotFoundError:return {"schema":1,"minute":0,"used":0,"records":[]},False
        try:
            d=json.loads(b,object_pairs_hook=no_dup,parse_constant=lambda _: (_ for _ in ()).throw(StoreError("unavailable")))
            need(type(d)is dict and set(d)=={"schema","minute","used","records"} and
                type(d["schema"])is int and d["schema"]==1 and type(d["minute"])is int and d["minute"]>=0 and
                type(d["used"])is int and 0<=d["used"]<=MAX_AUDIT_PER_MINUTE and
                type(d["records"])is list and len(d["records"])<=MAX_AUDIT_RECORDS,"unavailable")
            prev=None
            last_minute=0
            for x in d["records"]:
                need(type(x)is dict and set(x)=={"action","phase","outcome","minute"} and
                     type(x["minute"])is int and last_minute<=x["minute"]<=d["minute"],"unavailable")
                tokens(x["action"],x["phase"],x["outcome"],allow_reviewed=True)
                if prev is None:need(x["phase"]=="pre","unavailable");prev=x["action"]
                else:need(x["phase"]=="post" and x["action"]==prev,"unavailable");prev=None
                last_minute=x["minute"]
            # A pending action reserves its post write even if it persists over reboot.
            need(sum(x["minute"]==d["minute"] for x in d["records"])<=d["used"]<=MAX_AUDIT_PER_MINUTE,"unavailable")
            return d,True
        except (StoreError,UnicodeError,ValueError,TypeError,RecursionError):
            raise StoreError("unavailable") from None

    def audit_pending(self)->dict|None:
        """Owner recovery inspection, not a product tool; no content."""
        with self._guard():
            self._snapshot()
            d,_=self._load_audit()
            rec=d["records"]
            if not rec or rec[-1]["phase"]!="pre":
                return None
            return {k:rec[-1][k] for k in ("action","minute","outcome")}

    def acknowledge_pending(self,action:str)->dict:
        """Only a trusted owner CLI after review; neither replays nor undoes effect."""
        tokens(action,"post",REVIEWED,allow_reviewed=True)
        return self._append_audit(action,"post",REVIEWED,recovery=True)

    def audit(self,action:str,phase:str,outcome:str)->None:
        tokens(action,phase,outcome)
        self._append_audit(action,phase,outcome)

    def _append_audit(self,action,phase,outcome,recovery=False):
        with self._guard():
            self._snapshot()
            d,existing=self._load_audit()
            minute=int(time.time()//60)
            need(minute>=d["minute"],"unavailable")
            if minute>d["minute"]:d["minute"]=minute;d["used"]=0
            rec=d["records"]
            pending=rec[-1] if rec and rec[-1]["phase"]=="pre" else None
            if phase=="pre":
                need(pending is None,"unavailable")
                need(d["used"]+2<=MAX_AUDIT_PER_MINUTE,"quota")
                # Whole pairs are evicted; never remove pending pre.
                if len(rec)+2>MAX_AUDIT_RECORDS:del rec[:2]
            else:
                need(pending is not None and pending["action"]==action,"invalid" if recovery else "unavailable")
                need(d["used"]+1<=MAX_AUDIT_PER_MINUTE,"quota")
            rec.append({"action":action,"phase":phase,"outcome":outcome,"minute":minute})
            d["used"]+=1
            out=(json.dumps(d,ensure_ascii=True,separators=(",",":"))+"\n").encode("ascii")
            need(len(out)<=MAX_AUDIT_BYTES,"quota")
            self._atomic(LOG,out,create=not existing)
            return {"action":action,"minute":minute,"outcome":outcome}
