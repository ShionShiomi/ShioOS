#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the published YLP fixed 2 MiB ARMd layout, no trampolines/copies.
This is an unlocked-device experimental Android kernel payload, not a
signing or bootloader bypass tool; the upstream EL1 entry is unchanged.
"""
from pathlib import Path
import argparse,hashlib,struct
H=lambda b:hashlib.sha256(b).hexdigest()
BASE=0xc7800000
SIZE=0x200000
MOD=0x1000
CTL=0x100000
SEL=0x100
MODULE_SHA='9b7b59c4efeea4bfbf3666d523132ff78374e32176b9239f06ea752bf0bcc3b0'
CONTROL_SHA='1ae75ce8594b5a2c8d3a00f9882b8cb5695da312e144e8bc87848bf8b37dd442'
def need(x,m):
    if not x:raise ValueError(m)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('module',type=Path);ap.add_argument('control',type=Path);ap.add_argument('selection',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
    m=a.module.read_bytes();c=a.control.read_bytes();s=a.selection.read_bytes()
    need(H(m)==MODULE_SHA and len(m)==859248,'wrong M46 linked-relocated module')
    need(H(c)==CONTROL_SHA and len(c)==6551 and struct.unpack_from('>II',c)==(0xd00dfeed,len(c)),'wrong M30 control FDT')
    need(len(s)==188 and s[:8]==b'YLP181CG' and struct.unpack_from('<I',s,8)[0]==0 and any(s[12:28]) and any(s[-16:]),'wrong explicit current selection')
    need(SEL+len(s)<MOD and MOD+len(m)<CTL and CTL+len(c)<0x120000,'package extents')
    # Standard ARM64 Image header: direct branch from first instruction
    # to the published linked module's entry, no moving code or memory.
    branch=0x14000000|(MOD//4)
    hdr=struct.pack('<II6QII',branch,0xd503201f,0,SIZE,0xa,0,0,0,0x644d5241,0)
    need(len(hdr)==64,'kernel header size')
    b=bytearray(SIZE);b[:64]=hdr;b[SEL:SEL+len(s)]=s;b[MOD:MOD+len(m)]=m;b[CTL:CTL+len(c)]=c
    need(struct.unpack_from('<Q',b,16)[0]==len(b) and b[56:60]==b'ARMd','Image header')
    need(4*(struct.unpack_from('<I',b,0)[0]&0x3ffffff)==MOD,'direct branch target')
    need(b[MOD:MOD+len(m)]==m and b[CTL:CTL+len(c)]==c and b[SEL:SEL+len(s)]==s,'exact package contents')
    need(not any(b[64:SEL]) and not any(b[SEL+len(s):MOD]) and not any(b[MOD+len(m):CTL]) and not any(b[CTL+len(c):]),'unused ranges must be zero')
    with a.output.open('xb') as f:f.write(b)
    print('image_sha256',H(b),'bytes',len(b),'module_offset',hex(MOD),'control_offset',hex(CTL),'selection_offset',hex(SEL))
if __name__=='__main__':main()
