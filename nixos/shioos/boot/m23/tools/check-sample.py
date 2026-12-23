#!/usr/bin/env python3
"""Fixed offline specimen validation; never creates a payload output."""
import json
import sys
from pathlib import Path
import importlib.util
spec=importlib.util.spec_from_file_location("m23_fixed_vendor",Path(__file__).resolve().with_name("build_vendor.py"))
fixed=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixed)

def run():
    base=Path(__file__).resolve().parent.parent
    blob=fixed.read_local(base/'samples/vendor-companion.v4.fixture', fixed.VENDOR_LEN)
    fragment=fixed.read_local(base/'samples/vendor-fragment.cpio', fixed.FRAGMENT_LEN)
    fixed.need(fixed.digest(blob)==fixed.VENDOR_HASH)
    fixed.need(fragment==fixed.fragment_bytes())
    # Independently pinned public DTB hash; read a bounded in-memory slice only.
    dtb=blob[8192:8192+fixed.DTB_LEN]
    result=fixed.inspect_vendor(blob,dtb,fragment)
    expected=json.loads((base/'evidence/official-vendor-roundtrip.json').read_bytes())
    fixed.need(result==expected['vendor'])
    return result
if __name__=='__main__':
    try:
        print(json.dumps(run(),indent=2))
    except (OSError, ValueError, KeyError):
        print('REJECT fixed offline specimen',file=sys.stderr)
        raise SystemExit(2)
