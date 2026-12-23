#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Self-contained read-only inspection of the three fixed format samples.

No payload files produced, no device or signature operation. Independent input
hashes are fixed to the original publicly built components. All comparisons
happen in memory; no output is executable code.
"""
import importlib.util
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("m22_independent_checker", here / "verify_v4.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
roles = ("combined", "split-kernel", "split-ramdisk")
fixed = {
    "combined": (24354816, "d5367d977c0a79940ff71991c4609831927cb2baf8e4bd18922ddace5e23d326"),
    "split-kernel": (24350720, "5f6ad8bfb0de6ea1fec067418ead1c849030ad8cbedb48c9461f845ecdc6e8ca"),
    "split-ramdisk": (8192, "05a52f2319bc29eeb814aafa74f7527757984802559cb4b145e4980fa5635810"),
}
def run():
    specimens = {}
    for role in roles:
        p = here.parent / "samples" / (role + ".v4.fixture")
        checker.need(p.resolve(strict=True)==p, "noncanonical specimen path")
        data=checker.load(p)
        checker.need((len(data),checker.sha(data))==fixed[role], "fixture does not match actual fixed sample")
        specimens[role]=data
    # Compare against independent fixed *original* payload hashes; derive
    # slices from only the exact already hashed combined sample, never write.
    combined=specimens["combined"]
    image=combined[checker.PAGE:checker.PAGE+checker.IMAGE_SIZE]
    ro=checker.PAGE+checker.align(checker.IMAGE_SIZE)
    ramdisk=combined[ro:ro+2048]
    head=checker.check_fixed_inputs(image,ramdisk)
    observed={"schema":"shioos.m22.independent-v4-validation.v1",
              "arm64_image_header":head,"fixed_input_hashes_verified":True,
              "fixtures":[checker.inspect(specimens[role],image,ramdisk,role) for role in roles],
              "format_only":True,"device_access":False,"signature_verification":False,
              "deployment_authorized":False}
    expected=json.loads((here.parent/"evidence/independent-v4.json").read_bytes())
    checker.need(observed==expected, "report did not reproduce")
    return observed

if __name__=="__main__":
    try:
        print(json.dumps(run(),indent=2))
    except (OSError,ValueError,TypeError,KeyError):
        print("REJECT: exact sample, source payload or independent report mismatch",file=sys.stderr)
        raise SystemExit(2)
