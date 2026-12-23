import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from inactive_modules import (BOARD_RELEASE, dependency_table, inventory, load_lock,
                              module_paths, parse_display)

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"m6"))
from verify_guest import m11_board_probe, m11_native_display


class ModuleProof(unittest.TestCase):
    def test_real_lock_inventory_only(self):
        lock=load_lock(Path(__file__).resolve().parents[2]/"board-integration"/"build-lock.json")
        self.assertEqual(len(module_paths(lock["modules"])),36)
        self.assertEqual(lock["release"],BOARD_RELEASE)

    def test_index_missing_duplicate_cross_tree_are_rejected(self):
        names={"kernel/a.ko","updates/b.ko"}
        self.assertEqual(dependency_table("kernel/a.ko: updates/b.ko\nupdates/b.ko:\n",names),
                         {"kernel/a.ko":{"updates/b.ko"},"updates/b.ko":set()})
        for bad in ("kernel/a.ko:\n", "kernel/a.ko:\nkernel/a.ko:\nupdates/b.ko:\n",
                    "kernel/a.ko: ../fake.ko\nupdates/b.ko:\n",
                    "kernel/a.ko: kernel/a.ko\nupdates/b.ko:\n"):
            with self.assertRaises(ValueError):
                dependency_table(bad,names)

    def test_lookup_output_is_not_a_load_request(self):
        tree=Path("/nix/test/lib/modules/7.4.0-ylp-preview")
        self.assertEqual(parse_display(f"insmod {tree}/kernel/a.ko\n",tree),{"kernel/a.ko"})
        for adversarial in (f"install {tree}/kernel/a.ko\n",f"insmod {tree}/kernel/a.ko opt=1\n",
                            f"insmod {tree}/kernel/a.ko\ninsmod {tree}/kernel/a.ko\n",
                            "insmod /other/foo.ko\n"):
            with self.assertRaises(ValueError):
                parse_display(adversarial,tree)

    def test_inventory_rejects_modified_bytes_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            fs=root/"lib"/"modules"/BOARD_RELEASE
            (fs/"kernel").mkdir(parents=True)
            p=fs/"kernel/a.ko"
            elf=bytearray(64)
            elf[:7]=bytes.fromhex("7f454c46020101")
            elf[16]=1; elf[18]=183
            p.write_bytes(elf)
            dep=fs/"modules.dep"; dep.write_text("kernel/a.ko:\n")
            h={"kernel/a.ko":hashlib.sha256(elf).hexdigest()}
            ih={"modules.dep":hashlib.sha256(dep.read_bytes()).hexdigest()}
            self.assertEqual(inventory(root,h,ih)[1],{"kernel/a.ko":set()})
            # No outside file is traversed when the hash/regular-file checks fail.
            p.write_bytes(elf+b"x")
            with self.assertRaises(ValueError):
                inventory(root,h,ih)
            alt=fs/"elsewhere"; alt.write_bytes(elf)
            p.unlink(); p.symlink_to(alt)
            with self.assertRaises(ValueError):
                inventory(root,h,ih)

    def proof(self,phase,count,**updates):
        x=dict(phase=phase,inventory_verified=count,lookups=count,active_kernel="6.18.68",
            data_kernel="7.4.0-ylp-preview",uid=15008,cap_eff=0,cap_prm=0,cap_bnd=0,no_new_privs=True,
            active_board_tree_absent=True,no_board_named_modules_loaded=True,
            lock_sha256="705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f")
        x.update(updates)
        return "M11_BOARD_MODULES="+json.dumps(x)

    def test_m11_audit_needs_real_fences_and_callbacks_never_sums(self):
        d={"ready_published":3,"ready_with_fence":3,"fence_signals":3,"real_submissions":3,
            "presentations":3,"physical_presentations":3,"estimated_presentations":0,"truncated":False}
        trace=dict(loss_free=True,counts={k+"."+p:2
            for k in ("ffi.present_view","ffi.present_gl") for p in ("enter","return")})
        def text(x,t):
            return ("SHIO_M6_CAPTURE=window\n" + ("M7_STATS="+json.dumps(x)+"\n")*2
                   +"M9_STATS="+json.dumps(t)+"\nSHIO_M6_RETURN=0\n")
        self.assertEqual(m11_native_display(text(d,trace))["virtual_kms_audit_max"]["real_submissions"],3)
        for tweak in (dict(physical_presentations=0),dict(estimated_presentations=3),
                      dict(ready_with_fence=0),dict(truncated=True)):
            with self.assertRaises(ValueError):
                m11_native_display(text(dict(d,**tweak),trace))
        with self.assertRaises(ValueError):
            m11_native_display(text(d,dict(trace,loss_free=False)))

    def test_same_guest_phase_binding(self):
        pre=self.proof("pre",36); post=self.proof("post",0)
        data=pre+"\nSHIO_M6_CAPTURE=window\n"+post+"\nSHIO_M6_RETURN=0\n"
        x=m11_board_probe(data)
        self.assertEqual(x["module_checkpoints"][0]["lookups"],36)
        self.assertFalse(x["board_kernel_booted"])
        self.assertFalse(x["hardware_verified"])
        for y in (data.replace(pre,self.proof("pre",35)),
                  data.replace(post,self.proof("post",0,cap_bnd=False)),
                  data.replace(post,self.proof("post",0,no_board_named_modules_loaded=False)),
                  data.replace("SHIO_M6_RETURN=0","SHIO_M6_RETURN=65"),
                  "SHIO_M6_CAPTURE=window\n"+pre+"\n"+post+"\nSHIO_M6_RETURN=0\n"):
            with self.assertRaises((ValueError, TypeError)):
                m11_board_probe(y)


if __name__=="__main__":
    unittest.main()
