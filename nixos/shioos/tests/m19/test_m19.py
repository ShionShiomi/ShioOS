"""Offline design checks for durable builder path and output verification."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

P=Path(__file__).resolve().parent/"run-persistent-builder.py"
spec=importlib.util.spec_from_file_location("m19builder",P)
M=importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
G="/nix/store/"+"1"*32+"-nixos-system-ylp-w00-27.05pre-git"
OTHER="/nix/store/"+"2"*32+"-native-output"


class DurableOutput(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)
        (self.d/"generation").write_text(G+"\n")
        (self.d/"generated-paths").write_text(G+"\n"+OTHER+"\n")
        (self.d/"generated-store.export").write_bytes(b"synthetic unit fixture, not real NAR")
        self.ready()

    def ready(self):
        with (self.d/"READY.SHA256").open("w") as f:
            for n in ("generation","generated-paths","generated-store.export"):
                f.write(f"{hashlib.sha256((self.d/n).read_bytes()).hexdigest()}  {n}\n")

    def test_verified_results_have_expected_closure_and_hash(self):
        d=M.verify_ready(self.d,G)
        self.assertEqual(d["generation"],G)
        self.assertEqual(d["arch_results"],2)

    def test_does_not_accept_partial_export_without_ready(self):
        (self.d/"READY.SHA256").unlink()
        self.assertIsNone(M.verify_ready(self.d,G))

    def test_wrong_generation_not_inferred(self):
        with self.assertRaisesRegex(ValueError,"wrong native"):
            M.verify_ready(self.d,OTHER)

    def test_corrupt_NAR_rejected_even_when_filename_same(self):
        (self.d/"generated-store.export").write_bytes(b"different content")
        with self.assertRaisesRegex(ValueError,"checksum mismatch"):
            M.verify_ready(self.d,G)

    def test_unauthorized_export_index_path_rejected(self):
        (self.d/"generated-paths").write_text(G+"\n/tmp/not-nix\n")
        self.ready()
        with self.assertRaisesRegex(ValueError,"unexpected"):
            M.verify_ready(self.d,G)

    def test_writable_lower_refused(self):
        p=self.d/"fresh-base"
        p.write_bytes(b"not a real base")
        with self.assertRaisesRegex(ValueError,"writable base"):
            M.path(p,ro=True)

    def test_symlink_rejected_and_existing_output_not_overwritten(self):
        p=self.d/"alias"
        p.symlink_to(self.d/"generation")
        with self.assertRaisesRegex(ValueError,"regular"):
            M.path(p)
        with self.assertRaisesRegex(ValueError,"new ordinary"):
            M.pure_new(p)

if __name__=="__main__":
    unittest.main(verbosity=2)
