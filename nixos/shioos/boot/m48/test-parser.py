#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Synthetic FDT shape tests of the wrapper's read-only parser, not hardware."""
import pathlib,struct,subprocess,tempfile
B=lambda *v:struct.pack('>'+'I'*len(v),*v)
Q=lambda *v:struct.pack('>'+'Q'*len(v),*v)
def pad(b):return b+b'\0'*(-len(b)%4)
def fdt(board=b'YLP_W00_VB\0',spl=b'cont_splash_region\0',over=False,initover=False,wrongmem=False,memreserve=False,omitinit=False,halfinit=False):
    st=bytearray();strings=bytearray();offsets={}
    def begin(n):st.extend(B(1)+pad(n.encode()+b'\0'))
    def end():st.extend(B(2))
    def prop(n,d):
        if n not in offsets:offsets[n]=len(strings);strings.extend(n.encode()+b'\0')
        st.extend(B(3,len(d),offsets[n])+pad(d))
    begin('')
    prop('#address-cells',B(2));prop('#size-cells',B(2))
    begin('rootparam');prop('qcom,board_name',board);end()
    begin('memory');prop('reg',Q(0xa0000000,0x50000000 if wrongmem else 0x60000000)+b''.join(Q(0x200000000+i*0x200000,0x100000) for i in range(21)));end()
    begin('chosen')
    if not omitinit:prop('linux,initrd-start',Q(0xc7800000 if initover else 0xac000000))
    if not omitinit and not halfinit:prop('linux,initrd-end',Q(0xc7900000 if initover else 0xac100000))
    end()
    begin('reserved-memory');prop('#address-cells',B(2));prop('#size-cells',B(2));prop('ranges',b'')
    begin('splash_region');prop('reg',Q(0xfc800000,0x2b00000));prop('label',spl);end()
    for i in range(67):
        begin('other'+str(i))
        if i<49:prop('reg',Q(0xc7800000 if over and i==0 else 0x110000000+i*0x200000,0x100000))
        end()
    end();end();st.extend(B(9))
    reserve=(Q(0xc7800000,0x100000) if memreserve else b'')+Q(0,0)
    off=40+len(reserve); so=off+len(st)
    return B(0xd00dfeed,so+len(strings),off,so,40,17,16,0,len(strings),len(st))+reserve+st+strings
tests=[
    ('no-initrd',{'omitinit':True},0xc7a01000,0xa1000000,'1 1 22 68'),
    ('half-initrd',{'halfinit':True},0xc7a01000,0xa1000000,'0 0'),
    ('valid',{},0xc7a01000,0xa1000000,'1 1 22 68'),
    ('board',{'board':b'not_YLP\0'},0xc7a01000,0xa1000000,'0 0'),
    ('label',{'spl':b'other\0'},0xc7a01000,0xa1000000,'0 0'),
    ('reserved-overlap',{'over':True},0xc7a01000,0xa1000000,'1 0 22 68'),
    ('initrd-overlap',{'initover':True},0xc7a01000,0xa1000000,'1 0 22 68'),
    ('reserve-map',{'memreserve':True},0xc7a01000,0xa1000000,'1 0 22 68'),
    ('memory-excludes-splash',{'wrongmem':True},0xc7a01000,0xa1000000,'0 0'),
    ('source-overlap',{},0xc7a01000,0xc7800000,'1 0 22 68'),
    ('fdt-overlap',{},0xc7801000,0xa1000000,'1 0 22 68')]
with tempfile.TemporaryDirectory() as td:
    for name,kw,fp,sp,expected in tests:
        p=pathlib.Path(td)/'case.dtb';p.write_bytes(fdt(**kw))
        got=subprocess.check_output(['build/host-parser',str(p),hex(fp),hex(sp),'0x200000'],text=True).strip()
        assert got.startswith(expected),(name,got,expected)
        print(name,got)
    b=bytearray(fdt());b[4:8]=B(0xffffffff);p.write_bytes(b)
    got=subprocess.check_output(['build/host-parser',str(p),'0xc7a01000','0xa1000000','0x200000'],text=True).strip()
    assert got.startswith('0 0')
    print('invalid-total',got)
