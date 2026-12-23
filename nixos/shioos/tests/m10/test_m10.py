import io
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from m10_live import Ledger, same_child, open_log, exit_flags

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"m6"))
from verify_guest import (
    gles_control_evidence, m10_capture_phase, clock_update_pair, shell_clock_frame,
)

DRAW="SHIO_M9 seq=47 us=5000000 pid=12 tid=19 point=gl.glDrawElements phase=enter call=47 value=0"
RET="SHIO_M9 seq=48 us=9000000 pid=12 tid=19 point=gl.glDrawElements phase=return call=47 value=0"
META=("SHIO_M10_INPUT pid=12 tid=19 mode=4 count=30 type=5123 index_nonzero=1 ebo=1 fbo=1 "
      "vao=0 program=1 texture=1 w=1280 h=800 flags=7 observed=1 renderer=llvmpipe es=3.2 mesa=26.3.1")
PROF=("SHIO_M10_PROFILE errno=0 samples=3 chains=2 invalid=0 "
      "leaf=1,2,0,0,0,0,0 chain=1,2,0,0,0,0,0")
POLICY = "SHIO_M6_POLICY_OK=1\nM10_CONTROL_POLICY=uid15008-no-caps-measured\nSHIO_M6_RETURN=0\n"
GLES = (f"{POLICY}M10_CONTROL_SHA256={'7'*64}\nM10_CONTROL_EXIT=gbm:77\n"
        "M10_CONTROL route=gbm status=render-node-unavailable code=0\n"
        "M10_CONTROL route=surfaceless status=context renderer=llvmpipe es=3.2 mesa=26.3.1 uid=15008\n"
        "M10_CONTROL route=surfaceless status=enter pass=1\n"
        "M10_CONTROL route=surfaceless status=pixel pass=1 rgb=201,35,19 draw_us=200 readback_us=12\n"
        "M10_CONTROL route=surfaceless status=enter pass=2\n"
        "M10_CONTROL route=surfaceless status=pixel pass=2 rgb=37,217,79 draw_us=10 readback_us=12\n"
        "M10_CONTROL route=surfaceless status=success\nM10_CONTROL_EXIT=surfaceless:0\n")


class Collector(unittest.TestCase):
    def test_partial_lines_and_pair(self):
        d=Ledger()
        d.fetch(io.BytesIO((META+"\n"+DRAW[:18]).encode()))
        self.assertIsNone(d.draw)
        d.fetch(io.BytesIO((DRAW[18:]+"\n"+RET+"\n").encode()))
        self.assertEqual(d.draw,(47,5000000,12,19))
        self.assertEqual(d.exit_us,9000000)
        self.assertEqual(d.bound_params()["count"],30)
        self.assertEqual(d.bound_params()["mesa"],"26.3.1")
        self.assertEqual(d.bound_params()["observed"],1)

    def test_foreign_tid_is_not_paired(self):
        d=Ledger()
        d.parse(META.replace("tid=19","tid=29"))
        d.parse(DRAW)
        d.parse(RET.replace("tid=19","tid=29"))
        self.assertIsNone(d.bound_params())
        self.assertIsNone(d.exit_us)

    def test_multiple_first_metadata_fail_closed(self):
        d=Ledger()
        d.parse(META)
        d.parse(META)
        d.parse(DRAW)
        self.assertIsNone(d.bound_params())

    def test_identity_checks_exact_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=root/"12"; p.mkdir()
            (p/"status").write_text("PPid: 3\nUid: %s\n" % " ".join([str(os.geteuid())]*4))
            (p/"exe").symlink_to("/fixture/deniald")
            self.assertTrue(same_child(12,3,Path("/fixture/deniald"),root))
            self.assertFalse(same_child(12,4,Path("/fixture/deniald"),root))
            self.assertFalse(same_child(12,3,Path("/wrong/deniald"),root))

    def test_sidecar_log_must_be_regular_and_not_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=root/"a"
            p.write_text("owned")
            with open_log(p) as f:
                self.assertEqual(f.read(),b"owned")
            (root/"link").symlink_to(p)
            with self.assertRaises(OSError):
                open_log(root/"link")

    def test_perf_counts_reported_only_after_draw_pair(self):
        d=Ledger()
        d.parse(DRAW); d.parse(PROF)
        self.assertIsNone(d.profile)
        d.parse(RET); d.parse(PROF)
        self.assertEqual(d.profile["leaf"]["Gallium"],2)
        self.assertEqual(d.profile["samples"],3)
        x=Ledger()
        for line in (DRAW,RET,PROF.replace("samples=3","samples=2")): x.parse(line)
        self.assertIsNone(x.profile)

    def test_exit_summary_uses_closed_counters_not_raw_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"log"
            path.write_text("deniald: fatal error: fake /private/path\nFlutter timed out\n")
            sink=io.StringIO()
            with redirect_stdout(sink):
                exit_flags(path)
            text=sink.getvalue()
            self.assertNotIn("/private",text)
            counts=json.loads(text.split("=",1)[1])
            self.assertEqual((counts["fatal_error"],counts["raster-timeout"]),(1,1))

    def test_phase_requires_valid_same_draw_proof(self):
        row='M10_LIVE='+json.dumps({"point":"return","seq":47})+"\n"
        self.assertEqual(m10_capture_phase(row),"before-first-indexed-draw-return-observed")
        draw='M10_LIVE='+json.dumps({"point":"draw","seq":47,"proof":"own-launcher-child"})+"\n"
        self.assertEqual(m10_capture_phase(draw+row),"after-first-indexed-draw-return-observed")
        self.assertEqual(m10_capture_phase(draw+row.replace("47","48")),"before-first-indexed-draw-return-observed")

    def test_clock_checks_two_stable_regions_and_nonidentical_glyph_mask(self):
        def candidate(panel, date, shift, valid=True):
            bitmap=bytearray(4000)
            bitmap[shift:shift+1000]=bytes([1])*1000
            return {"workspaces":{"mask_sha256":panel},"date":{"mask_sha256":date}}, {"clock":bitmap}, valid
        a=candidate("same-panel","same-date",0)
        b=candidate("same-panel","same-date",200)
        self.assertEqual(clock_update_pair(a,b),400)
        self.assertIsNone(clock_update_pair(a,a))
        self.assertIsNone(clock_update_pair(a,candidate("changed-panel","same-date",200)))
        self.assertIsNone(clock_update_pair(a,candidate("same-panel","other-date",200)))
        self.assertIsNone(clock_update_pair(a,candidate("same-panel","same-date",200,False)))

    def test_full_panel_variant_requires_larger_than_noise_and_does_not_mix_with_sparse(self):
        anchors={"workspaces":{"mask_sha256":"a"},"date":{"mask_sha256":"b"}}
        base={"variant":"full-panel-clock",**anchors}
        a=(base,{"clock":bytearray([1]*160+[0]*80)},True)
        almost=(base,{"clock":bytearray([1]*159+[0]*81)},True)
        next_minute=(base,{"clock":bytearray([0]*13+[1]*155+[0]*72)},True)
        self.assertIsNone(clock_update_pair(a,almost))
        self.assertEqual(clock_update_pair(a,next_minute),21)
        self.assertIsNone(clock_update_pair(
            a,({"variant":"sparse-desktop-clock",**anchors},next_minute[1],True)))

    def test_black_or_wrong_mode_has_no_sparse_shell_signature(self):
        small={"width":800,"height":600}
        self.assertIsNone(shell_clock_frame(b"",small))
        z=bytes(1280*800*3)
        a=shell_clock_frame(z,{"width":1280,"height":800,"lit_sample_percent":0,"quantized_colors":1})
        self.assertFalse(a[2])
        self.assertEqual(a[0]["clock"]["lit_pixels"],0)

    def test_gles_colors_are_not_drm_present(self):
        r=gles_control_evidence(GLES)
        self.assertTrue(r["routes"]["surfaceless"]["two_synthetic_colors_verified"])
        self.assertFalse(r["routes"]["gbm"]["two_synthetic_colors_verified"])
        self.assertFalse(r["desktop_verified"])
        self.assertFalse(r["virtual_scanout_verified"])

    def test_reject_wrong_color_or_mixed_desktop_proof(self):
        for s in (GLES.replace("rgb=37,217,79","rgb=37,217,78"),
                  GLES+"SHIO_M6_EVIDENCE={}\n",
                  GLES.replace("uid=15008","uid=0"),
                  GLES.replace("surfaceless:0","surfaceless:77")):
            with self.assertRaises(ValueError):
                gles_control_evidence(s)


if __name__=="__main__":
    unittest.main()
