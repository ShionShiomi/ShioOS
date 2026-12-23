from pathlib import Path
import tempfile
import unittest
from m9_stats import inspect_thread,parse_stat,summarize

def ev(seq,p,phase,call=0,value=0,tid=18,pid=17):
    return f"SHIO_M9 seq={seq} us={1000+20*seq} pid={pid} tid={tid} point={p} phase={phase} call={call} value={value}"

class Ledger(unittest.TestCase):
    def report(self,*rows):
        return summarize("\n".join(rows))
    def test_gl_and_present_correlation(self):
        m=self.report(ev(1,"ffi.target_create","enter",1),ev(2,"ffi.target_create","return",1,1),
            ev(3,"ffi.damage","enter",3,1),ev(4,"ffi.damage","return",3,1),
            ev(5,"gl.glDrawArrays","enter",5),ev(6,"gl.glDrawArrays","return",5),
            ev(7,"ffi.present_view","enter",7,tid=19))
        self.assertTrue(m["loss_free"])
        d=m["latest_damage"]
        self.assertEqual(d["target_create_return"]["seq"],2)
        self.assertEqual(d["gl_calls_count"],1)
        self.assertEqual(d["first_present"]["name"],"ffi.present_view")
    def test_not_claiming_drawing_from_resolve(self):
        m=self.report(ev(1,"resolve.glDrawArrays","mark",value=1),
            ev(2,"ffi.damage","enter",2,1),ev(3,"ffi.damage","return",2,1))
        self.assertEqual(m["wrapped_GL"],["glDrawArrays"])
        self.assertEqual(m["latest_damage"]["gl_calls_count"],0)
    def test_missing_return_and_foreign_tid(self):
        m=self.report(ev(1,"ffi.damage","enter",1,1),ev(2,"ffi.damage","return",1,1),
            ev(3,"gl.glClientWaitSync","enter",3),ev(4,"gl.glDrawArrays","enter",4,tid=99))
        self.assertEqual(m["latest_damage"]["last_pending_gl"]["name"],"gl.glClientWaitSync")
        self.assertEqual(m["latest_damage"]["gl_calls_count"],1)
    def test_numeric_GLES_names_are_not_corruption(self):
        d=self.report(ev(1,"resolve.glFramebufferTexture2D","mark",value=1),
            ev(2,"ffi.damage","enter",2,1),ev(3,"ffi.damage","return",2,1),
            ev(4,"gl.glFramebufferTexture2D","enter",4),
            ev(5,"gl.glFramebufferTexture2D","return",4))
        self.assertTrue(d["loss_free"])
        self.assertEqual(d["wrapped_GL"],["glFramebufferTexture2D"])
        self.assertEqual(d["latest_damage"]["gl_calls_count"],1)

    def test_nonzero_damage_is_distinct_from_empty_fbo(self):
        m=self.report(ev(1,"ffi.damage","enter",1,0),ev(2,"ffi.damage","return",1,0))
        self.assertEqual(m["nonzero_damage_returns"],0)
        self.assertIsNone(m["latest_damage"])
    def test_missing_and_mixed_fail_closed(self):
        rows=ev(1,"ffi.damage","enter",1,1)
        for bad in (ev(2,"ffi.damage","return",1,1,tid=12),
                    ev(2,"ffi.damage","return",1,1,pid=99),
                    ev(3,"ffi.damage","return",1,1),
                    ev(2,"gl.unknown","mark")):
            d=self.report(rows,bad)
            self.assertFalse(d["loss_free"])
            self.assertIsNone(d["latest_damage"])
    def test_queue_does_not_mean_task_ran(self):
        d=self.report(ev(1,"raster.task_post","enter",1),ev(2,"raster.task_post","return",1),
            ev(3,"ffi.damage","enter",3,1),ev(4,"ffi.damage","return",3,1))["latest_damage"]
        self.assertTrue(d["queued_task_no_run_observed"])
        self.assertIsNone(d["first_task_run"])
    def test_stat_trustworthy_field_positions(self):
        stat="18 (denial (thread)) "+" ".join(["S"]+["0"]*10+["11","5"]+["0"]*6+["12345"])
        self.assertEqual(parse_stat(stat),("S",16,12345))
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); p=base/"17"; t=p/"task"/"18"; t.mkdir(parents=True)
            (p/"comm").write_text("deniald\n")
            (t/"status").write_text("Tgid: 17\nUid: 123 123 123 123\nNoNewPrivs: 1\nCapEff: 00\nCapPrm: 00\nCapBnd: 00\n")
            (t/"stat").write_text(stat)
            (t/"wchan").write_text("futex_wait_queue")
            s=inspect_thread(17,18,base,123,100)
            self.assertEqual((s["state"],s["cpu_ticks"],s["wchan"]),("S",16,"futex_wait_queue"))
            self.assertFalse(inspect_thread(17,18,base,124,100)["observed"])

if __name__=="__main__":
    unittest.main()
