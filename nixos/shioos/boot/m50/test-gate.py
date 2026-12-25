#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Restricted instruction-level interpreter for the linked entry gate only.
No hardware, U-Boot, or storage emulation. Unknown instructions fail."""
from pathlib import Path
import struct
b=Path('build/Image').read_bytes()
S=1<<64
MASK=S-1
BASE=0xc7800000
SIZE=0x200000
def sx(v,n):return (v^(1<<(n-1)))-(1<<(n-1))
def run(base,el=4,sctlr=0,daif=0x1c0,args=(0xc7a01000,0,0,0),spsel=0):
    r=list(args)+[0]*28;pc=0;z=c=False
    def subflags(a,d):return a==d,a>=d
    for _ in range(60):
        if pc in (0x1000,0x1c0000):
            return ('direct' if pc==0x1000 else 'fallback',tuple(r[:4]),daif,spsel)
        w=struct.unpack_from('<I',b,pc)[0];n=pc+4
        if w==0xd503205f:return ('park',tuple(r[:4]),daif,spsel)
        if w&0xfc000000==0x14000000:n=pc+4*sx(w&0x3ffffff,26)
        elif w&0xff000010==0x54000000:
            cond=w&15
            take={0:z,1:not z,2:c,3:not c,9:(not c or z)}[cond]
            if take:n=pc+4*sx((w>>5)&0x7ffff,19)
        elif w&0xff000000==0xb5000000:
            if r[w&31]:n=pc+4*sx((w>>5)&0x7ffff,19)
        elif w==0xd5384244:r[4]=el
        elif w==0xf100109f:z,c=subflags(r[4],4)
        elif w==0xd5034fdf:daif|=0x3c0
        elif w==0xd5381005:r[5]=sctlr
        elif w==0x528200a6:r[6]=0x1005
        elif w==0x320700c6:r[6]|=0x2000000
        elif w==0x6a0600bf:z,c=(r[5]&r[6])==0,False
        elif w==0xaa020027:r[7]=r[1]|r[2]
        elif w==0xaa0300e7:r[7]|=r[3]
        elif w==0xd50041bf:spsel=1
        elif w&0x9f000000==0x10000000:
            imm=sx((((w>>5)&0x7ffff)<<2)|((w>>29)&3),21)
            r[w&31]=(base+pc+imm)&MASK
        elif w==0xd2b8f00a:r[10]=BASE
        elif w==0xeb0a013f:z,c=subflags(r[9],r[10])
        elif w==0xb148012b:
            v=r[9]+SIZE;r[11]=v&MASK;z,c=r[11]==0,v>=S
        elif w==0x9148014c:r[12]=r[10]+SIZE
        elif w==0xeb0a017f:z,c=subflags(r[11],r[10])
        elif w==0xeb0c013f:z,c=subflags(r[9],r[12])
        else:raise AssertionError(f'unknown instruction {pc:#x}: {w:#x}')
        pc=n
    raise AssertionError('gate did not terminate')
tests=[
 ('exact, D inherited clear',BASE,{},'direct'),
 ('exact, D inherited set',BASE,{'daif':0x3c0},'direct'),
 ('exact, SPSel 0',BASE,{'spsel':0},'direct'),
 ('before exactly adjacent',BASE-SIZE,{},'fallback'),
 ('after exactly adjacent',BASE+SIZE,{},'fallback'),
 ('disjoint lower',0xa1000000,{},'fallback'),
 ('disjoint upper',0xd0000000,{},'fallback'),
 ('partial overlap before',BASE-0x1000,{},'park'),
 ('partial overlap after',BASE+0x1000,{},'park'),
 ('address wrap',S-0x1000,{},'park'),
 ('EL2',BASE,{'el':8},'park'),
 ('MMU on',BASE,{'sctlr':1},'park'),
 ('D-cache on',BASE,{'sctlr':4},'park'),
 ('I-cache on',BASE,{'sctlr':0x1000},'park'),
 ('big endian',BASE,{'sctlr':0x2000000},'park'),
 ('x1 nonzero',BASE,{'args':(0xc7a01000,1,0,0)},'park'),
 ('x2 nonzero',BASE,{'args':(0xc7a01000,0,1,0)},'park'),
 ('x3 nonzero',BASE,{'args':(0xc7a01000,0,0,1)},'park'),
]
for name,base,kw,expected in tests:
    got,args,d,s=run(base,**kw)
    assert got==expected,(name,got,expected)
    assert args==kw.get('args',(0xc7a01000,0,0,0)),name
    if got!='park':assert d==0x3c0 and s==1,(name,d,s)
    print(name,got)
assert len(b)==SIZE and b[56:60]==b'ARMd' and struct.unpack_from('<Q',b,16)[0]==SIZE
print(len(tests),'actual gate instruction-stream cases passed')
