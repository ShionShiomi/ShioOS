import unittest

from render_stats import trace_summary
from scanout_control import check_color, control_sequence, markers


def frame(rgb, w=128, h=128):
    return f"P6\n{w} {h}\n255\n".encode() + bytes(rgb) * w * h


def event(n, name, phase, call, value=0, tid=4, us=None):
    return f"SHIO_M8 seq={n} us={us if us is not None else 4*n} tid=ThreadId({tid}) event={name} phase={phase} call={call} value={value}"


class VTControl(unittest.TestCase):
    def test_two_colors_pass_only_matching_epoch(self):
        red = frame((170, 0, 0))
        blue = frame((0, 0, 170))
        self.assertTrue(check_color(red, (128, 128), "red")["matched"])
        self.assertTrue(check_color(blue, (128, 128), "blue")["matched"])
        self.assertFalse(check_color(red, (128, 128), "blue")["matched"])
        self.assertNotEqual(check_color(red, (128, 128), "red")["capture_sha256"],
                            check_color(blue, (128, 128), "blue")["capture_sha256"])

    def test_black_grey_and_other_color_never_pass(self):
        for rgb in ((0, 0, 0), (210, 210, 210), (4, 240, 11)):
            for epoch in ("red", "blue"):
                self.assertFalse(check_color(frame(rgb), (128, 128), epoch)["matched"])

    def test_malformed_ppm_and_mode_fail_closed(self):
        for raw, mode in [(frame((170, 0, 0))[:-1], (128, 128)), (frame((170, 0, 0)), (256, 128)),
                          (b"P3\n128 128\n255\n", (128, 128))]:
            with self.assertRaises(ValueError):
                check_color(raw, mode, "red")

    def test_marker_order_and_duplicate_rejected(self):
        red = "M8_CONTROL=red mode=1280x800\r\n"
        blue = "M8_CONTROL=blue mode=1280x800\r\n"
        self.assertEqual(markers("other\r\n" + red + blue), [("red", (1280, 800)), ("blue", (1280, 800))])
        for text in (blue+red, red+red, red+blue.replace("800", "600")):
            with self.assertRaises(ValueError):
                markers(text)

    def test_fixture_paints_bounded_region(self):
        seq = control_sequence(25, 80, "red")
        self.assertTrue(seq.startswith(b"\x1b[?25l\x1b[0;41m\x1b[2J"))
        self.assertIn(b"\x1b[25;1H", seq)
        self.assertNotIn(b"\x1b[26;1H", seq)
        with self.assertRaises(ValueError):
            control_sequence(25, 800, "red")


class TraceLedger(unittest.TestCase):
    def study(self, rows):
        return trace_summary("\n".join(rows))

    def test_pairs_ffi_broker_and_first_present_on_same_thread(self):
        rows = [
            event(1, "ffi.damage", "enter", 1, 1),
            event(2, "broker.damage", "enter", 2, 1),
            event(3, "broker.lookup_return", "mark", 0, 1),
            event(4, "broker.damage", "return", 2, 2),
            event(5, "ffi.damage", "return", 1, 2),
            event(6, "ffi.present", "enter", 6, tid=8),
            event(7, "ffi.present_view", "enter", 7),
            event(8, "ffi.present_view", "return", 7, 1),
        ]
        summary = self.study(rows[::-1])  # cross-thread output order can differ
        self.assertTrue(summary["loss_free"])
        f = summary["first_latest_nonzero_damage"][0]
        self.assertEqual(f["exit"]["value"], 2)
        self.assertEqual(f["broker_exit"]["seq"], 4)
        self.assertEqual(f["same_thread_first_present"]["name"], "ffi.present_view")

    def test_damage_entry_only_never_claims_return_or_lockup(self):
        incomplete = self.study([event(1, "ffi.damage", "enter", 1, 1)])
        self.assertTrue(incomplete["loss_free"])
        self.assertIsNone(incomplete["first_latest_nonzero_damage"][0]["exit"])
        self.assertNotIn("deadlock", str(incomplete))

    def test_evidence_of_later_raster_not_confused_with_present(self):
        x = self.study([event(1, "ffi.damage", "enter", 1, 1),
                        event(2, "ffi.damage", "return", 1, 0),
                        event(3, "ffi.clear_current", "enter", 3),
                        event(4, "raster.sentinel_run", "enter", 4),
                        event(5, "raster.sentinel_run", "return", 4, 0)])
        f = x["first_latest_nonzero_damage"][0]
        self.assertEqual(f["same_thread_sentinel"]["seq"], 4)
        self.assertEqual(f["same_thread_clear"]["seq"], 3)
        self.assertIsNone(f["same_thread_first_present"])

    def test_gap_duplicate_mismatched_return_and_late_stamp_rejected(self):
        start = event(1, "ffi.damage", "enter", 1, 1)
        for tail in ([event(3, "ffi.damage", "return", 1)],
                     [event(2, "ffi.damage", "return", 1, tid=2)],
                     [start], [event(2, "ffi.damage", "return", 1, us=1)]):
            self.assertFalse(self.study([start, *tail])["loss_free"])

    def test_panic_fallback_not_normal_return(self):
        x = self.study([event(1, "ffi.damage", "enter", 1, 1),
                        event(2, "broker.damage", "enter", 2, 1),
                        event(3, "broker.damage", "aborted", 2),
                        event(4, "ffi.damage", "return", 1, -2)])
        f = x["first_latest_nonzero_damage"][0]
        self.assertEqual(f["broker_exit"]["phase"], "aborted")
        self.assertEqual(f["exit"]["value"], -2)

    def test_saturated_and_unknown_events_mark_unsupported(self):
        self.assertTrue(self.study([event(4097, "trace.limit", "mark", 0)])["saturated"])
        self.assertFalse(self.study([event(1, "password.invalid", "mark", 0)])["loss_free"])
        self.assertIsNone(trace_summary("unrelated"))

    def test_present_after_new_damage_not_attributed_to_earlier(self):
        s = self.study([event(1, "ffi.damage", "enter", 1, 1),
                        event(2, "ffi.damage", "return", 1, 1),
                        event(3, "ffi.damage", "enter", 3, 1),
                        event(4, "ffi.damage", "return", 3, 1),
                        event(5, "ffi.present", "enter", 5)])
        a, b = s["first_latest_nonzero_damage"]
        self.assertIsNone(a["same_thread_first_present"])
        self.assertEqual(b["same_thread_first_present"]["at"]["seq"], 5)


if __name__ == "__main__":
    unittest.main()
