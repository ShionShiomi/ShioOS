#!/usr/bin/env python3
import fcntl,hashlib,json,os,stat,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from store import Store, StoreError, MAX_NOTE_BYTES, MAX_TOTAL_BYTES,MAX_NOTES,MAX_AUDIT_RECORDS,MAX_AUDIT_PER_MINUTE

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.path=tempfile.TemporaryDirectory(prefix="shio-store-",dir=os.environ.get("TMPDIR","/tmp"))
        self.addCleanup(self.path.cleanup)
        self.parent=Path(self.path.name)
        assert stat.S_IMODE(self.parent.stat().st_mode)==0o700
        self.where=self.parent/"notebook"
        self.s=Store(self.where)
        self.addCleanup(self.s.close)
    def err(self,code,fn,*args):
        with self.assertRaises(StoreError) as cm:fn(*args)
        self.assertEqual(cm.exception.code,code)
        self.assertEqual(str(cm.exception),code)
    def enter(self,a="write"):
        self.s.audit(a,"pre","pending")
    def leave(self,a="write",o="ok"):
        self.s.audit(a,"post",o)
    def write(self,n,t,exp=None):
        self.enter()
        result=self.s.put(n,t,exp)
        self.leave()
        return result
    def log(self):
        return json.loads((self.where/".audit.json").read_text())
    def test_ordinary_create_edit_read_index_restart(self):
        self.assertNotEqual(os.getuid(),0)
        self.assertEqual(os.getuid(),os.geteuid())
        caps=Path("/proc/self/status").read_text()
        for k in ("CapEff","CapPrm","CapAmb"): self.assertEqual(int(next(x for x in caps.splitlines() if x.startswith(k+":")).split()[1],16),0)
        p=self.write("Diary.md","中文笔记\n")
        self.assertEqual(p["sha256"],hashlib.sha256("中文笔记\n".encode()).hexdigest())
        q=self.write("Diary.md","第二版 🌙\t\n",p["sha256"]);self.assertNotEqual(q["sha256"],p["sha256"])
        self.enter("read");self.assertEqual(self.s.get("Diary.md"),q);self.leave("read")
        self.enter("list");self.assertEqual(self.s.index(),[{"name":"Diary.md","sha256":q["sha256"],"bytes":len(q["text"].encode())}]);self.leave("list")
        self.s.close();self.s=Store(self.where);self.addCleanup(self.s.close)
        self.enter("read");self.assertEqual(self.s.get("Diary.md"),q);self.leave("read")
        self.assertEqual(stat.S_IMODE(self.where.stat().st_mode),0o700)
        for f in self.where.iterdir():
            self.assertEqual(stat.S_IMODE(f.stat().st_mode),0o600)
            self.assertEqual(f.stat().st_nlink,1)
            self.assertEqual(f.stat().st_uid,os.getuid())
        trail=(self.where/".audit.json").read_text()
        self.assertNotIn("Diary",trail);self.assertNotIn(q["sha256"],trail);self.assertNotIn(q["text"],trail)
    def test_revision_conflict(self):
        p=self.write("a.txt","one")
        self.enter();self.err("conflict",self.s.put,"a.txt","overwrite",None);self.leave(o="conflict")
        self.enter();self.err("conflict",self.s.put,"a.txt","overwrite","0"*64);self.leave(o="conflict")
        self.err("invalid",self.s.put,"a.txt","overwrite","invalid")
        self.assertEqual(self.s.get("a.txt"),p)
    def test_missing_update(self):
        self.err("conflict",self.s.put,"a.txt","text","0"*64)
        self.err("invalid",self.s.get,"a.txt")
    def test_restrict_names(self):
        for n in ("../outside.txt","/tmp/test.txt",".secret.txt","a/b.txt","a..txt","a.ps1","a.sh","a.py","a.txt.exe","a\n.txt","a b.txt","note$.txt","a"*50+".txt","a.TXT"):
            with self.subTest(n=n):self.err("invalid",self.s.put,n,"plain",None)
        self.assertEqual(self.s.index(),[])
    def test_unicode_and_control(self):
        p=self.s.put("a.txt","你好\n\t👋",None);self.assertEqual(self.s.get("a.txt"),p)
        for t in ("hello\x00","hello\x1b[2J","hello\r","a\ufeff","\ud800"):
            with self.subTest(t=repr(t)):self.err("invalid",self.s.put,"b.txt",t,None)
        self.err("quota",self.s.put,"b.txt","你"*MAX_NOTE_BYTES,None)
    def test_note_size_total_and_count_quota(self):
        self.err("quota",self.s.put,"z.txt","x"*(MAX_NOTE_BYTES+1),None)
        for i in range(MAX_TOTAL_BYTES//MAX_NOTE_BYTES):
            self.s.put(f"n{i}.txt","x"*MAX_NOTE_BYTES,None)
        self.err("quota",self.s.put,"one.txt","a",None)
        for i in range(MAX_TOTAL_BYTES//MAX_NOTE_BYTES,MAX_NOTES):
            self.s.put(f"n{i}.txt","",None)
        self.assertEqual(len(self.s.index()),MAX_NOTES)
        self.err("quota",self.s.put,"too.txt","",None)
    def test_symlink_name_denied(self):
        outside=self.parent/"sentinel";outside.write_text("UNCHANGED")
        os.symlink(outside,self.where/"evil.txt")
        self.err("denied",self.s.put,"valid.txt","cannot",None)
        self.err("denied",self.s.get,"evil.txt");self.err("denied",self.s.index)
        self.assertEqual(outside.read_text(),"UNCHANGED")
    def test_hardlink_denied(self):
        outside=self.parent/"sentinel";outside.write_text("UNCHANGED");outside.chmod(0o600)
        os.link(outside,self.where/"hard.txt")
        self.err("denied",self.s.put,"hard.txt","cannot",None)
        self.assertEqual(outside.read_text(),"UNCHANGED")
    def test_fifo_nonblock_denied(self):
        os.mkfifo(self.where/"pipe.txt",0o600)
        self.err("denied",self.s.index)
    def test_bad_mode_denied(self):
        p=self.s.put("a.txt","unchanged",None)
        (self.where/"a.txt").chmod(0o644)
        self.err("denied",self.s.get,"a.txt")
        self.assertEqual((self.where/"a.txt").read_text(),p["text"])
    def test_symlink_parent_and_state(self):
        link=self.parent/"alias";os.symlink(self.where,link)
        with self.assertRaises(StoreError):Store(link)
        with self.assertRaises(StoreError):Store(link/"child")
        outside=self.parent/"not-private";outside.mkdir(mode=0o755)
        self.err("denied",Store,outside/"state")
    def test_unknown_metadata_no_silent_write(self):
        (self.where/"mystery.bin").write_bytes(b"abc")
        self.err("denied",self.s.put,"safe.txt","cannot",None)
        self.err("denied",self.enter)
    def test_pre_audit_pending_persists(self):
        self.enter("write")
        self.s.close();self.s=Store(self.where);self.addCleanup(self.s.close)
        self.err("unavailable",self.enter,"read")
        self.err("unavailable",self.leave,"read")
        self.leave("write","error")
        self.enter("read");self.leave("read")
        self.assertEqual([r["phase"] for r in self.log()["records"]],["pre","post","pre","post"])
    def test_invalid_audit_only_closed_vocab(self):
        self.err("invalid",self.s.audit,"personal.txt","pre","pending")
        self.err("invalid",self.s.audit,"read","pre","ok")
        self.err("invalid",self.s.audit,"read","post","secret")
        self.assertFalse((self.where/".audit.json").exists())
    def test_audit_symlink_never_follows(self):
        outside=self.parent/"dest";outside.write_text("KEEP")
        os.symlink(outside,self.where/".audit.json")
        self.err("denied",self.enter)
        self.assertEqual(outside.read_text(),"KEEP")
    def test_audit_corruption_fails_closed(self):
        self.enter();self.leave()
        (self.where/".audit.json").write_text('{"schema":1,"schema":1}')
        self.err("unavailable",self.enter)
        self.s.close();self.err("unavailable",Store,self.where)
    def test_rate_reservation_and_rollover(self):
        with patch("store.time.time",return_value=100000*60):
            for _ in range(MAX_AUDIT_PER_MINUTE//2):
                self.enter();self.leave()
            self.err("quota",self.enter)
        with patch("store.time.time",return_value=100001*60):
            self.enter();self.leave()
            self.assertEqual(self.log()["used"],2)
            for _ in range(MAX_AUDIT_PER_MINUTE//2-1):
                self.enter("read");self.leave("read")
            self.assertLessEqual(len(self.log()["records"]),MAX_AUDIT_RECORDS)
            self.assertEqual(self.log()["records"][0]["phase"],"pre")
        with patch("store.time.time",return_value=100000*60):
            self.err("unavailable",self.enter)
    def test_atomic_failure_original_survives(self):
        p=self.s.put("a.txt","original",None)
        with patch("store.os.replace",side_effect=OSError("detail must not cross")):
            self.err("unavailable",self.s.put,"a.txt","changed",p["sha256"])
        self.assertEqual(self.s.get("a.txt"),p)
        self.assertFalse(any(n.name.startswith("._tmp") for n in self.where.iterdir()))
    def test_parent_mode_change_after_open(self):
        self.parent.chmod(0o755)
        try:self.err("denied",self.s.index)
        finally:self.parent.chmod(0o700)
    def test_contending_store_returns_without_hang(self):
        other=Store(self.where)
        try:
            fd=os.open(self.where/".lock",os.O_RDWR)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                start=time.monotonic();self.err("unavailable",other.index)
                self.assertLess(time.monotonic()-start,0.8)
            finally:os.close(fd)
            self.assertEqual(other.index(),[])
        finally:other.close()
    def test_owner_recovery_after_restart_preserves_unknown_effect(self):
        self.enter("write")
        created=self.s.put("a.txt","effect was committed",None)
        self.s.close();self.s=Store(self.where);self.addCleanup(self.s.close)
        pending=self.s.audit_pending()
        self.assertEqual(set(pending),{"action","minute","outcome"})
        self.assertEqual(pending["action"],"write");self.assertEqual(pending["outcome"],"pending")
        self.err("invalid",self.s.audit,"write","post","reviewed_unknown")
        res=self.s.acknowledge_pending("write")
        self.assertEqual(res["outcome"],"reviewed_unknown")
        self.assertIsNone(self.s.audit_pending());self.assertEqual(self.s.get("a.txt"),created)
        rec=self.log()["records"];self.assertEqual(rec[0]["outcome"],"pending");self.assertEqual(rec[1]["outcome"],"reviewed_unknown")
        self.s.close();self.s=Store(self.where);self.addCleanup(self.s.close)
        self.enter("read");self.leave("read")
    def test_owner_recovery_wrong_and_no_pending_rejected(self):
        self.assertIsNone(self.s.audit_pending())
        self.err("invalid",self.s.acknowledge_pending,"write")
        self.enter("write")
        before=(self.where/".audit.json").read_bytes()
        self.err("invalid",self.s.acknowledge_pending,"read")
        self.err("invalid",self.s.acknowledge_pending,"user.txt")
        self.assertEqual(before,(self.where/".audit.json").read_bytes())
        self.s.acknowledge_pending("write")
        self.err("invalid",self.s.acknowledge_pending,"write")
    def test_owner_recovery_cannot_clear_malformed_audit(self):
        self.enter("write")
        path=self.where/".audit.json"
        path.write_text('{"schema":1,"records":[]}')
        before=path.read_bytes()
        self.err("unavailable",self.s.audit_pending)
        self.err("unavailable",self.s.acknowledge_pending,"write")
        self.assertEqual(before,path.read_bytes())
    def test_brief_index_contention_released_then_once(self):
        other=Store(self.where)
        self.addCleanup(other.close)
        held=threading.Event()
        attempt=threading.Event()
        released=threading.Event()
        errors=[]
        def holder():
            try:
                fd=os.open(self.where/".lock",os.O_RDWR)
                try:
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    held.set()
                    if not attempt.wait(1):raise AssertionError("waiter not started")
                    # Simulate a very short read lock, not timed work retry.
                    released.wait(0.04)
                finally:
                    os.close(fd)
            except Exception as exc:errors.append(type(exc).__name__)
            finally:released.set()
        t=threading.Thread(target=holder,daemon=True)
        t.start()
        try:
            self.assertTrue(held.wait(1))
            attempt.set()
            start=time.monotonic()
            self.assertEqual(other.index(),[])
            self.assertLess(time.monotonic()-start,0.8)
        finally:
            released.set();t.join(1)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors,[])
    def test_clean_close(self):
        self.s.close();self.s.close();self.err("unavailable",self.s.index)
if __name__=="__main__":unittest.main(verbosity=2)
