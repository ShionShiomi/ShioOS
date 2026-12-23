#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate an offline UFS resource control tree only from the pinned public board DTB."""
import argparse, hashlib, pathlib, struct, subprocess, tempfile
from collections import defaultdict
SOURCE='2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138'
HOST='/soc@0/ufs@1d84000'
PHY='/soc@0/phy@1d80000'
def cells(b):
    if len(b)%4: raise ValueError('partial cell')
    return struct.unpack('>'+str(len(b)//4)+'I',b)
def props(blob):
    if hashlib.sha256(blob).hexdigest()!=SOURCE: raise ValueError('expected pinned public YLP base DTB, not a device dump')
    _,total,st,ss,_,_,_,_,sl,bs=struct.unpack_from('>10I',blob)
    assert total==len(blob)
    s=blob[st:st+bs]; names=blob[ss:ss+sl]; p=0; stack=[]; tree={}
    while p<len(s):
        tok=struct.unpack_from('>I',s,p)[0];p+=4
        if tok==1:
            end=s.index(0,p); stack.append(s[p:end].decode()); p=(end+4)&~3
            path='/'.join(stack) or '/'; tree[path]={}
        elif tok==2: stack.pop()
        elif tok==3:
            n,k=struct.unpack_from('>II',s,p);p+=8
            name=names[k:names.index(0,k)].decode();tree['/'.join(stack) or '/'][name]=s[p:p+n];p=(p+n+3)&~3
        elif tok==4: pass
        elif tok==9: break
        else: raise ValueError('bad token')
    return tree
def project(tree):
    use=defaultdict(set)
    ids={cells(v['phandle'])[0]:k for k,v in tree.items() if 'phandle' in v}
    def keep(node,names):
        use[node].update(set(names.split())&tree[node].keys())
    def provider(addr):
        dest=ids[addr];keep(dest,'compatible status reg phandle');return dest
    def bindings(node,prop,width):
        keep(node,prop)
        seq=list(cells(tree[node][prop])); deps=[]
        while seq:
            q=provider(seq.pop(0)); keep(q,width); n,=cells(tree[q][width])
            if n>len(seq): raise ValueError('bad specifier')
            del seq[:n];deps.append(q)
        return deps
    for node in [HOST,PHY]:
        keep(node,'compatible reg status clock-names')
    keep(HOST,'interconnect-names dma-coherent interrupts')
    keep(PHY,'#phy-cells phandle')
    if bindings(HOST,'phys','#phy-cells')!=[PHY]: raise ValueError('unmatched PHY')
    bindings(HOST,'iommus','#iommu-cells')
    bindings(HOST,'interconnects','#interconnect-cells')
    clocks=set(bindings(HOST,'clocks','#clock-cells')+bindings(PHY,'clocks','#clock-cells'))
    rpmh=next(q for q in clocks if b'qcom,kaanapali-rpmh-clk\0' in tree[q]['compatible'])
    for xo in bindings(rpmh,'clocks','#clock-cells'): keep(xo,'clock-frequency')
    n=HOST
    while 'interrupt-parent' not in tree[n]:
        if n=='/': raise ValueError('missing IRQ parent')
        n=n.rsplit('/',1)[0] or '/'
    keep(n,'interrupt-parent');gic=provider(cells(tree[n]['interrupt-parent'])[0]);keep(gic,'#interrupt-cells interrupt-controller')
    # Include original bus path, cell widths and address translation for every selected node.
    for n in list(use):
        while n!='/':
            n=n.rsplit('/',1)[0] or '/';keep(n,'#address-cells #size-cells ranges')
    use['/'].discard('compatible')
    out=['/dts-v1/;','/* Generated only from pinned public Linux board DTB; underlying source licenses apply. */']
    def emit(n,depth):
        tab='\t'*depth;out.append(tab+('/' if n=='/' else n.rsplit('/',1)[1])+' {')
        if n=='/': out.append(tab+'\tcompatible = "shioos,ylp-ufs-resource-contract";')
        for k in sorted(use[n]):
            v=tree[n][k];out.append(tab+'\t'+k+(' = ['+v.hex(' ')+']' if v else '')+';')
        for kid in sorted(k for k in use if k!='/' and (k.rsplit('/',1)[0] or '/')==n):emit(kid,depth+1)
        out.append(tab+'};')
    emit('/',0);return '\n'.join(out)+'\n'
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('public_dtb',type=pathlib.Path);ap.add_argument('output',type=pathlib.Path);a=ap.parse_args()
    dts=project(props(a.public_dtb.read_bytes()))
    # Explicitly non-bootable resource description. No chosen, memory, firmware state or selector.
    a.output.with_suffix('.dts').write_text(dts)
    subprocess.run(['dtc','-q','-I','dts','-O','dtb','-o',str(a.output),str(a.output.with_suffix('.dts'))],check=True)
