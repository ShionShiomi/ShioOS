#!/usr/bin/env python3
"""Read-only verification of this exact non-deployable research ELF copy."""
import importlib.util
import json
from pathlib import Path
import sys
spec=importlib.util.spec_from_file_location('elf_verify',Path(__file__).resolve().with_name('verify_elf_copy.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def main():
    base=Path(__file__).resolve().parent.parent
    p=Path(sys.argv[1]) if len(sys.argv)==2 else base/'component/u-boot-public.elf'
    m.need(len(sys.argv)<=2,'expected at most one local file')
    d=m.read(p);m.need(len(d)==1095280 and m.hash_bytes(d)=='c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66','does not match frozen ELF')
    _,_,_,loads,alloc,debug=m.parse(d)
    m.need(len(loads)==1 and len(alloc)==9 and not debug,'unexpected load, alloc or debug sections')
    m.need(loads[0][4]==549528 and loads[0][-1]=='f1a8d4caede41d9b540a1da107d33186deae4feeacb6af213323106d0a23d875','load extent or bytes not matched')
    markers=(b'/tmp/',b'/work/src',b'/work/obj',b'BEGIN PRIVATE KEY')
    m.need(not any(x in d for x in markers),'known private marker present')
    return {'exact_frozen_ELF_verified':True,'machine':'AArch64','elf_type':'ET_DYN','file_bytes':len(d),'file_sha256':m.hash_bytes(d),'load_count':1,'load_bytes':loads[0][4],'load_sha256':loads[0][-1],'allocated_sections':9,'debug_sections':0,'known_build_path_markers_absent':True,'target_executed':False,'device_contact':False,'physical_placement_verified':False}
if __name__=='__main__':
    try: print(json.dumps(main(),indent=2))
    except (OSError,ValueError): print('REJECT fixed research ELF',file=sys.stderr);raise SystemExit(2)
