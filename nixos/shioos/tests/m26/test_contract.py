# SPDX-License-Identifier: MIT
"""Guard and result-parser checks. These do not substitute for the real VM run."""
import io,json,unittest,sys
from pathlib import Path
import build,verify_vm

class Contracts(unittest.TestCase):
    def test_unsafe_debugfs_names(self):
        for raw in ("/tmp/has space","/tmp/a\nrm","/tmp/x'","relative","/tmp/a;w"):
            with self.assertRaises(ValueError):build.safe(Path(raw))
    def test_registry_duplicate_or_truncated(self):
        a="/nix/store/"+"a"*32+"-p\nsha256:test\n3\n\n0\n"
        self.assertEqual(len(build.registry(a.encode())),1)
        with self.assertRaises(ValueError): build.registry((a+a).encode())
        with self.assertRaises((StopIteration,RuntimeError)):build.registry(a[:-3].encode())
    def test_missing_handoff_fails(self):
        with self.assertRaises(ValueError):verify_vm.verify("SHIO_LAYER_RETURN=0 phase=complete\nreboot: Power down")
    def test_bad_return_and_fake_sort_rejected(self):
        facts={"architecture":"aarch64","uid":1000,"caps":0,"default_grant":False,"retained_denial":True,"sort":"apple green\npear\n","counts":{"newline_count":3,"word_count":4,"bytes":22},"files_seen":2,"watcher_revision_changed":True,"read_denied_write":True,"overwrite_denied":True,"path_escape_denied":True}
        def trace(x):
            return "\n".join(("Running in initrd","Switching root.","<<< NixOS Stage 2 >>>","booting system configuration "+verify_vm.TOP,"SHIO_LAYER_PROBE="+json.dumps(x),"SHIO_LAYER_RETURN=0 phase=complete","reboot: Power down"))
        self.assertTrue(verify_vm.verify(trace(facts))["poweroff"])
        with self.assertRaises(ValueError):verify_vm.verify(trace(facts).replace("RETURN=0","RETURN=1"))
        for change in ({"uid":0},{"sort":"pear\napple green\n"},{"files_seen":0},{"read_denied_write":False}):
            with self.assertRaises(ValueError):verify_vm.verify(trace(facts|change))
if __name__=="__main__":unittest.main()
