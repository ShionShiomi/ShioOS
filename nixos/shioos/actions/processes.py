#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fixed, unprivileged local subprocess actions; trusted packager configuration only.

Caller data is never an argument, program path, environment or process identity.
This is a narrow local action component, not a shell or a sandbox for arbitrary
executables. The packager must use audited, non-forking single-process programs.
"""
from _ctypes import dlopen, dlsym, call_function
import os
import resource
from _signal import SIGKILL
import stat
import sys
from types import MappingProxyType

MAX_INPUT_BYTES=16384
MAX_OUTPUT_BYTES=32768
MAX_RECIPE_SECONDS=2.0
MAX_SPAWN_SECONDS=1.0
MAX_CHILDREN=4
MAX_CONFIG_IDS=16
MAX_ARGS=12
MAX_ARG_BYTES=2048
ENV=MappingProxyType({"LANG":"C","LC_ALL":"C","TZ":"UTC","PATH":"/nonexistent","HOME":"/nonexistent"})
# A fresh isolated Python interpreter runs child_main on each fixed exec.
# Keep scheduler/config-only imports out of its one-second startup budget.
if __name__ != "__main__":
    import re
    import selectors
    import subprocess
    import threading
    import time
    from pathlib import Path
    IDENT=re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
    HELPER=os.path.realpath(__file__)
UNSUPPORTED_EXEC={"sh","bash","dash","ash","zsh","fish","ksh","csh","tcsh","busybox","sudo","su","doas","pkexec","env","xargs","systemctl","nsenter","unshare"}

class ProcessError(ValueError):
    pass

class SpawnFailure(ProcessError):
    """Fixed non-sensitive, driver-observed phase only."""
    def __init__(self, phase):
        if phase not in {"handshake_timeout","child_setup_failed"}:
            raise ValueError("invalid phase")
        self.phase=phase
        super().__init__(phase)

def need(ok,msg):
    if not ok: raise ProcessError(msg)

def ordinary_uid():
    # Linux only. Fail closed if cap metadata unavailable.
    try:
        status={}
        with open("/proc/self/status", encoding="ascii", errors="replace") as stream:
            lines=stream.readlines()
        for line in lines:
            key, sep, value=line.partition(":")
            if sep and key in {"Uid","CapEff","CapPrm","CapInh","CapAmb"}:
                status[key]=value.strip()
        ids=[int(x) for x in status["Uid"].split()]
        return len(ids)==4 and len(set(ids))==1 and ids[0]>0 and ids[0]==os.getuid()==os.geteuid() and all(
            int(status[x],16)==0 for x in ("CapEff","CapPrm","CapInh","CapAmb"))
    except (OSError,KeyError,ValueError):
        return False

def executable(path):
    need(isinstance(path,str) and os.path.isabs(path),"nonabsolute executable")
    need(os.path.normpath(path)==path and ".." not in path.split("/"),"noncanonical configured path")
    try:
        r=os.path.realpath(path,strict=True); mode=os.stat(r).st_mode
    except OSError:
        raise ProcessError("fixed executable unavailable") from None
    need(stat.S_ISREG(mode) and not mode & (stat.S_ISUID|stat.S_ISGID|0o022) and os.access(r,os.X_OK),
         "fixed executable not suitable")
    need(os.path.basename(path).lower() not in UNSUPPORTED_EXEC and os.path.basename(r).lower() not in UNSUPPORTED_EXEC,
         "shell/launcher executable rejected")
    return r

def frozen_config(v):
    need(type(v) is dict and len(v)<=MAX_CONFIG_IDS,"invalid trusted recipe/app configuration")
    r={}
    for name,args in v.items():
        need(type(name) is str and IDENT.fullmatch(name) and type(args) is tuple and 0<len(args)<=MAX_ARGS,
             "invalid fixed command")
        need(all(type(x) is str and 0<len(x.encode("utf-8"))<=MAX_ARG_BYTES and "\0" not in x for x in args),
             "invalid fixed argument")
        # Packager may use an absolute interpreter for a known immutable script,
        # but never a code-string command or shell flag.
        target=executable(args[0])
        if re.match(r"^(python|perl|ruby|node|lua|php|js|tclsh)",Path(target).name.lower()):
            need(not any(x in ("-c","--command","-e","--eval") or x.startswith("--eval=") for x in args[1:]),"inline command rejected")
        # Freeze both the validated canonical executable and trusted original
        # argv0 basename. GNU coreutils multicall dispatch depends on argv0;
        # callers cannot supply either field.
        r[name]=(target,args[0],*args[1:])
    return MappingProxyType(r)

def limit(which, soft, hard=None):
    """Tighten only, never raise an externally supplied resource ceiling."""
    oldsoft,oldhard=resource.getrlimit(which)
    want_hard=soft if hard is None else hard
    def lower(a,b):
        return b if a==resource.RLIM_INFINITY else min(a,b)
    newhard=lower(oldhard,want_hard)
    newsoft=min(lower(oldsoft,soft),newhard)
    resource.setrlimit(which,(newsoft,newhard))

def child_main(mode,parent,ready,argv):
    """Internal helper; set limits/no-new-privileges before fixed exec."""
    try:
        need(ordinary_uid() and mode in ("recipe","app"),"not ordinary child")
        need(len(argv)>=2 and executable(argv[1])==argv[0],"fixed argv0 target changed")
        need(os.getppid()==parent,"owner process vanished")
        # Preserve session scope even if owner disappears without close().
        # Linux PR_SET_PDEATHSIG, PR_SET_NO_NEW_PRIVS are reductions only.
        # The pinned CPython runtime ships these same C-level FFI functions.
        # Fixed libc symbol, five constant integer arguments, no user input.
        # Avoid high-level ctypes and its sysconfig import per cold child.
        prctl=dlsym(dlopen(None),"prctl")
        need(call_function(prctl,(1,SIGKILL,0,0,0))==0,"parent death guard unavailable")
        need(os.getppid()==parent,"owner process vanished")
        need(call_function(prctl,(38,1,0,0,0))==0,"no-new-privileges unavailable")
        limit(resource.RLIMIT_CORE,0)
        limit(resource.RLIMIT_NOFILE,32)
        limit(resource.RLIMIT_FSIZE,65536)
        limit(resource.RLIMIT_NPROC,0) # ordinary UID: no child fork/thread creation
        limit(resource.RLIMIT_AS,256*1024*1024 if mode=="recipe" else 512*1024*1024)
        limit(resource.RLIMIT_CPU,2 if mode=="recipe" else 30,3 if mode=="recipe" else 31)
        # Close the handshake fd on successful exec; an error sends a fixed byte.
        os.set_inheritable(ready,False)
        os.execve(argv[0],argv[1:],dict(ENV))
    except BaseException:
        try:os.write(ready,b"E")
        except OSError:pass
        os._exit(125)

def stop_owned(child, grace=0.25):
    """Only signal our Popen child, never a caller-supplied ID/group."""
    if child.poll() is None:
        child.terminate()
    try:
        return child.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        child.kill()
        return child.wait(timeout=1.0)

def close_streams(child):
    for f in (child.stdin, child.stdout, child.stderr):
        if f is not None:
            f.close()

class Processes:
    def __init__(self,recipes:dict,apps:dict):
        need(ordinary_uid(),"ordinary UID without capabilities required")
        self._recipes=frozen_config(recipes)
        self._apps=frozen_config(apps)
        self._children={}
        self._locked=threading.RLock()
        self._closed=False
    def _allowed(self):
        return not self._closed and ordinary_uid()
    def _result(self, identifier, kind, state, ok, **more):
        return {"ok":ok,kind:identifier,"state":state,**more}
    def _reject(self,kind,code):
        # Unknown caller IDs and input text are not reflected to logs/replies.
        return {"ok":False,kind:None,"state":"rejected","error":code}
    def _spawn(self,argv,mode):
        need(self._allowed(),"unprivileged session unavailable")
        # The helper path and target come from the packager, not request data.
        x=executable(argv[1])
        need(x==argv[0],"fixed executable changed")
        r,w=os.pipe()
        child=None
        try:
            child=subprocess.Popen([sys.executable,"-I","-S",HELPER,"--internal-child",mode,str(os.getpid()),str(w),*argv],
                stdin=subprocess.PIPE if mode=="recipe" else subprocess.DEVNULL,
                stdout=subprocess.PIPE if mode=="recipe" else subprocess.DEVNULL,
                stderr=subprocess.PIPE if mode=="recipe" else subprocess.DEVNULL,
                cwd="/",env=dict(ENV),close_fds=True,pass_fds=(w,),start_new_session=True)
        finally:
            os.close(w)
            if child is None:os.close(r)
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(r,selectors.EVENT_READ)
                if not sel.select(MAX_SPAWN_SECONDS):raise SpawnFailure("handshake_timeout")
                if os.read(r,1)!=b"":raise SpawnFailure("child_setup_failed")
            return child
        except BaseException:
            stop_owned(child)
            close_streams(child)
            raise
        finally:
            os.close(r)
    def run(self,recipe_id,text):
        with self._locked:
            kind="recipe"
            if not self._allowed():return self._reject(kind,"session_unavailable")
            if type(recipe_id) is not str or recipe_id not in self._recipes:return self._reject(kind,"unknown_id")
            if type(text) is not str:return self._reject(kind,"invalid_text")
            # Reject long input before encoding; cap UTF-8 bytes as well.
            if len(text)>MAX_INPUT_BYTES:return self._reject(kind,"input_limit")
            try:data=text.encode("utf-8")
            except UnicodeError:return self._reject(kind,"invalid_text")
            if len(data)>MAX_INPUT_BYTES:return self._reject(kind,"input_limit")
            if "\0" in text:return self._reject(kind,"invalid_text")
            try:child=self._spawn(self._recipes[recipe_id],"recipe")
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                phase=exc.phase if isinstance(exc,SpawnFailure) else "parent_setup_failed"
                return self._result(recipe_id,kind,"failed",False,error="spawn_failed",spawn_stage=phase)
            return self._collect(child,recipe_id,data)
    def _collect(self,child,name,data):
        state="failed";rc=None; out={"stdout":bytearray(),"stderr":bytearray()}
        deadline=time.monotonic()+MAX_RECIPE_SECONDS
        try:
            with selectors.DefaultSelector() as sel:
                for stream,tag in ((child.stdout,"stdout"),(child.stderr,"stderr")):
                    os.set_blocking(stream.fileno(),False);sel.register(stream,selectors.EVENT_READ,tag)
                if data:
                    os.set_blocking(child.stdin.fileno(),False);sel.register(child.stdin,selectors.EVENT_WRITE,"stdin")
                else:child.stdin.close()
                sent=0;total=0
                state="completed"
                while sel.get_map():
                    remaining=deadline-time.monotonic()
                    if remaining<=0:state="timed_out";break
                    events=sel.select(remaining)
                    if not events:state="timed_out";break
                    for key,mask in events:
                        stream=key.fileobj;tag=key.data
                        if tag=="stdin":
                            try:sent+=os.write(stream.fileno(),data[sent:sent+4096])
                            except BlockingIOError:continue
                            except BrokenPipeError:sent=len(data)
                            if sent==len(data):sel.unregister(stream);stream.close()
                        else:
                            try:b=os.read(stream.fileno(),min(4096,MAX_OUTPUT_BYTES-total+1))
                            except BlockingIOError:continue
                            if not b:sel.unregister(stream);stream.close();continue
                            if total+len(b)>MAX_OUTPUT_BYTES:
                                out[tag].extend(b[:MAX_OUTPUT_BYTES-total]);state="output_limit";break
                            out[tag].extend(b);total+=len(b)
                    if state!="completed":break
            if state=="completed":
                try:rc=child.wait(timeout=max(0,deadline-time.monotonic()))
                except subprocess.TimeoutExpired:state="timed_out"
                else:
                    if rc!=0:state="failed"
        except (OSError,ValueError,subprocess.SubprocessError):
            state="failed"
        finally:
            if child.poll() is None:rc=stop_owned(child)
            else:rc=child.returncode
            close_streams(child)
        return self._result(name,"recipe",state,state=="completed",returncode=rc,
            stdout=out["stdout"].decode("utf-8","ignore"),stderr=out["stderr"].decode("utf-8","ignore"))
    def _reap(self):
        # Called only under lock; remove children that have really exited.
        for name,child in list(self._children.items()):
            if child.poll() is not None:
                close_streams(child);del self._children[name]
    def app(self,app_id,verb):
        with self._locked:
            kind="app"
            if not self._allowed():return self._reject(kind,"session_unavailable")
            if type(app_id) is not str or app_id not in self._apps:return self._reject(kind,"unknown_id")
            if type(verb) is not str or verb not in ("start","status","stop"):return self._reject(kind,"unknown_verb")
            self._reap()
            child=self._children.get(app_id)
            if verb=="status":
                return self._result(app_id,kind,"running" if child else "stopped",True)
            if verb=="stop":
                if child:
                    rc=stop_owned(child);close_streams(child);del self._children[app_id]
                    return self._result(app_id,kind,"stopped",True,returncode=rc)
                return self._result(app_id,kind,"stopped",True)
            if child:return self._result(app_id,kind,"running",True,already_running=True)
            if len(self._children)>=MAX_CHILDREN:return self._result(app_id,kind,"rejected",False,error="app_limit")
            try:child=self._spawn(self._apps[app_id],"app")
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                phase=exc.phase if isinstance(exc,SpawnFailure) else "parent_setup_failed"
                return self._result(app_id,kind,"failed",False,error="spawn_failed",spawn_stage=phase)
            # Observe a brief stable live period after the helper's exec handshake.
            try:rc=child.wait(timeout=0.06)
            except subprocess.TimeoutExpired:
                self._children[app_id]=child
                return self._result(app_id,kind,"running",True,already_running=False)
            close_streams(child)
            return self._result(app_id,kind,"failed",False,error="exited_during_start",returncode=rc)
    def close(self):
        with self._locked:
            self._closed=True
            failed=False
            for name,child in list(self._children.items()):
                try:
                    stop_owned(child)
                except (OSError,subprocess.SubprocessError):
                    failed=True
                else:
                    del self._children[name]
                finally:
                    close_streams(child)
            if failed:raise ProcessError("owned-child cleanup incomplete")
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

if __name__=="__main__":
    # This is an internal helper invocation only; no stdin or JSON command parser.
    if len(sys.argv)>=7 and sys.argv[1]=="--internal-child":
        child_main(sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),tuple(sys.argv[5:]))
    raise SystemExit(2)
