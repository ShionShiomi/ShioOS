#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Corruption controls on actual offline M22 fixture bytes, memory-only."""
import argparse,importlib.util,json,struct,sys
from pathlib import Path
p=Path(__file__).with_name("verify_v4.py")
spec=importlib.util.spec_from_file_location("verify_v4",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
a=argparse.ArgumentParser()
for n in ("image","ramdisk","combined","split-kernel","split-ramdisk"):
 a.add_argument("--"+n,type=Path,required=True)
x=a.parse_args();i=m.load(x.image);r=m.load(x.ramdisk);m.check_fixed_inputs(i,r)
combined=m.load(x.combined);ks=m.load(x.split_kernel);rs=m.load(x.split_ramdisk)
cases=[]
for b,role in ((combined,"combined"),(ks,"split-kernel"),(rs,"split-ramdisk")):
 m.inspect(b,i,r,role)
cases.append("three real fixed raw specimens accepted independently")
def reject(b,role="combined"):
 try:m.inspect(b,i,r,role)
 except m.Reject:return
 raise ValueError("corruption accepted")
def mutate(offset,value):
 q=bytearray(combined);q[offset]=value;return q
for offset,value,label in ((0,0,"magic"),(8,combined[8]^1,"kernel size"),(20,0,"header size"),
 (24,1,"reserved"),(40,3,"version"),(44,65,"cmdline"),(1580,1,"signature size"),
 (1584,1,"header padding"),(4096,combined[4096]^1,"Image byte"),
 (4096+m.align(len(i)),combined[4096+m.align(len(i))]^1,"ramdisk byte")):
 reject(mutate(offset,value));cases.append(label+" rejected")
if len(r)%m.PAGE:
 tail=4096+m.align(len(i))+len(r);reject(mutate(tail,1));cases.append("ramdisk padding rejected")
reject(combined+b"\0");cases.append("trailing byte rejected")
reject(combined[:-1]);cases.append("truncation rejected")
reject(ks,"combined");cases.append("split role mismatch rejected")
print(json.dumps({"verified_cases":cases,"count":len(cases),"real_fixture_bytes_mutated_in_memory_only":True,
                  "original_files_modified":False,"device_access":False},indent=2))
