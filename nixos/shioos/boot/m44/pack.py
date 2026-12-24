#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Package the first-light Image using a genuine owner's GKI v4 template.
Unlocked-device test only: standard unsigned hash footer; no OEM signing key,
no change to vbmeta, verification flags, bootloader or other partitions.
"""
import argparse,hashlib,pathlib,re,struct,subprocess,sys
H=lambda b:hashlib.sha256(b).hexdigest()
PAGE=4096
AVB_SHA='14dc8d6ec533f551ec05ffd9a986ced0fd1290a201f62c91dad329dd51dfe3ed'
def need(x,m):
    if not x:raise ValueError(m)
def main():
    p=argparse.ArgumentParser();p.add_argument('stock',type=pathlib.Path);p.add_argument('image',type=pathlib.Path);p.add_argument('avbtool',type=pathlib.Path);p.add_argument('output',type=pathlib.Path);a=p.parse_args()
    need(H(a.avbtool.read_bytes())==AVB_SHA,'unpinned tool')
    run=lambda *x:subprocess.check_output([sys.executable,str(a.avbtool),*map(str,x)],text=True)
    s=a.stock.read_bytes();i=a.image.read_bytes()
    need(len(s)==100663296 and s[:8]==b'ANDROID!' and struct.unpack_from('<I',s,40)[0]==4 and struct.unpack_from('<I',s,12)[0]==0 and s[-64:-60]==b'AVBf','wrong stock template')
    need(i[56:60]==b'ARMd' and len(i)==struct.unpack_from('<Q',i,16)[0] and len(i)%PAGE==0 and len(i)<2<<20,'wrong firstlight Image')
    need(a.output.name=='boot.img' and not a.output.exists(),'new boot.img only')
    info=run('info_image','--image',a.stock)
    def field(name):return re.search(r'^\s*'+re.escape(name)+r':\s*(.+?)\s*$',info,re.M).group(1)
    need(field('Partition Name')=='boot' and field('Hash Algorithm')=='sha256' and field('Flags')=='0','template contract')
    need(field('Rollback Index')=='0' and field('Rollback Index Location')=='0','template rollback contract')
    salt=field('Salt');need(re.fullmatch('[0-9a-f]+',salt),'bad salt')
    props=re.findall(r"^\s*Prop: (\S+) -> '(.*)'$",info,re.M)
    # No signature from the stock image is copied or represented as valid.
    head=bytearray(s[:PAGE]);struct.pack_into('<I',head,8,len(i));struct.pack_into('<I',head,1580,0)
    with a.output.open('xb') as f:f.write(head+i)
    run('add_hash_footer','--image',a.output,'--partition_size',len(s),'--partition_name','boot','--hash_algorithm','sha256','--algorithm','NONE','--salt',salt,*[v for k,d in props for v in ('--prop',k+':'+d)])
    b=a.output.read_bytes();need(len(b)==len(s) and b[:PAGE]==head and b[PAGE:PAGE+len(i)]==i,'output readback')
    run('verify_image','--image',a.output)
    final=run('info_image','--image',a.output)
    need(re.search(r'^Algorithm:\s+NONE$',final,re.M) and re.findall(r"^\s*Prop: (\S+) -> '(.*)'$",final,re.M)==props,'unsigned metadata mismatch')
    print('output_sha256',H(b),'output_bytes',len(b),'image_sha256',H(i),'properties_preserved',len(props))
if __name__=='__main__':main()
