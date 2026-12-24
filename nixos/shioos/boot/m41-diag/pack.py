#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import argparse,ctypes,ctypes.util,hashlib,struct
from pathlib import Path
PIN='633fc4b16649b02df329d9ce256cb39865f6c61dfd7c894b02760baa4eb29bec'
BB='7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34'
PAGE=4096
h=lambda b:hashlib.sha256(b).hexdigest()
def need(x,msg):
    if not x:raise ValueError(msg)
lz=ctypes.CDLL(ctypes.util.find_library('lz4'))
lz.LZ4_decompress_safe.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int]
lz.LZ4_compressBound.argtypes=[ctypes.c_int]
lz.LZ4_compress_HC.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int]
def decode(rd):
    need(rd[:4]==b'\x02\x21\x4c\x18','legacy LZ4 magic')
    n=struct.unpack_from('<I',rd,4)[0];need(n+8==len(rd),'one exact LZ4 block')
    out=ctypes.create_string_buffer(8<<20)
    s=lz.LZ4_decompress_safe(rd[8:],out,n,len(out));need(s>0,'decode');return out.raw[:s]
def entries(raw):
    i=0
    while True:
        hd=raw[i:i+110];need(len(hd)==110 and hd[:6]==b'070701','CPIO header')
        v=[int(hd[6+j*8:14+j*8],16) for j in range(13)]
        i+=110;ns=v[11];need(ns>0 and raw[i+ns-1]==0,'CPIO name')
        name=raw[i:i+ns-1];i=(i+ns+3)&~3;data=raw[i:i+v[6]];i=(i+v[6]+3)&~3
        need(len(data)==v[6],'CPIO data');yield name,v,data
        if name==b'TRAILER!!!':need(not any(raw[i:]),'CPIO tail');break
def pack(rows):
    out=bytearray()
    for name,v,data in rows:
        v=list(v);v[6]=len(data);v[11]=len(name)+1
        out+=b'070701'+b''.join(f'{x:08x}'.encode() for x in v)+name+b'\0'
        out+=b'\0'*(-len(out)%4);out+=data;out+=b'\0'*(-len(out)%4)
    out+=b'\0'*(-len(out)%512);return bytes(out)
def extract(img):
    need(img[:8]==b'ANDROID!' and struct.unpack_from('<I',img,8)[0]==0 and struct.unpack_from('<I',img,40)[0]==4,'init_boot v4 only')
    n=struct.unpack_from('<I',img,12)[0];need(n>0 and n+PAGE<=len(img),'ramdisk length')
    return list(entries(decode(img[PAGE:PAGE+n])))
def main():
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('init',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    src=a.source.read_bytes();need(h(src)==PIN,'wrong M41 init_boot');new=a.init.read_bytes();need(new.startswith(b'#!/bin/busybox sh\n') and (b'ro,noload,nodev,nosuid,noexec' in new),'wrong diagnostic init')
    old=extract(src);need(sum(n==b'init' for n,_,_ in old)==1,'init count');need(h(next(d for n,_,d in old if n==b'bin/busybox'))==BB,'wrong BusyBox')
    rows=[(n,v,new if n==b'init' else d) for n,v,d in old];raw=pack(rows)
    out=ctypes.create_string_buffer(lz.LZ4_compressBound(len(raw)));s=lz.LZ4_compress_HC(raw,out,len(raw),len(out),12);need(s>0,'compress')
    rd=b'\x02\x21\x4c\x18'+struct.pack('<I',s)+out.raw[:s]
    need(decode(rd)==raw,'LZ4 check');head=bytearray(src[:PAGE]);struct.pack_into('<I',head,12,len(rd))
    img=bytes(head)+rd+b'\0'*(-len(rd)%PAGE)
    checked=extract(img);need(len(checked)==len(rows),'entry count')
    for (name,v,data),(n,w,d) in zip(rows,checked):need(name==n and data==d and v[1]==w[1] and v[9:11]==w[9:11],'CPIO readback')
    need(len(img)<=8388608,'too large')
    with a.output.open('xb') as f:f.write(img)
    print(f'{h(img)} {len(img)} {a.output.name}')
if __name__=='__main__':main()
