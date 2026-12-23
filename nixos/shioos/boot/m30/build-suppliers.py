#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate a U-Boot supplier control tree using only the hash-locked public board DTB."""
import argparse,hashlib,pathlib as P,runpy,struct,subprocess
from collections import defaultdict
H='/soc@0/ufs@1d84000'; Y='/soc@0/phy@1d80000'; R='/soc@0/rsc@18900000'; U='/soc@0/phy@88e3000'; G='/soc@0/clock-controller@100000'; T='/soc@0/pinctrl@f100000'
START=[H,Y,R,R+'/clock-controller',R+'/power-controller',R+'/bcm-voter',R+'/regulators-1/ldo1','/clocks/xo-board','/clocks/bi-tcxo-div2',T,U,G,'/interconnect-1']+['/soc@0/interconnect@'+v for v in ('16e0000','1680000','31100000','1500000','1600000')]
WIDTH={'clocks':'#clock-cells','resets':'#reset-cells','power-domains':'#power-domain-cells','phys':'#phy-cells','reset-gpios':'#gpio-cells','iommus':'#iommu-cells','interconnects':'#interconnect-cells'}
BASIC='compatible status reg reg-names phandle #address-cells #size-cells ranges #clock-cells #reset-cells #power-domain-cells #phy-cells #iommu-cells #interconnect-cells #gpio-cells #interrupt-cells gpio-controller interrupt-controller clock-frequency clock-mult clock-div clock-output-names qcom,pmic-id no-map'
def words(b):return list(struct.unpack('>%dI'%(len(b)//4),b))
def generate(t):
    refs={words(v['phandle'])[0]:n for n,v in t.items() if 'phandle' in v}
    cmd=[n for n,v in t.items() if b'qcom,cmd-db' in v.get('compatible',b'').split(b'\0')]
    if len(cmd)!=1:raise ValueError('command DB not unique')
    graph={};todo=[]
    def seed(n):
        if n not in graph:
            if n not in t:raise ValueError('missing '+n)
            graph[n]=set();todo.append(n)
    for n in START+cmd:seed(n)
    def keep(n,ks):
        for k in ks:
            if k not in t[n] or k in graph[n]:continue
            graph[n].add(k);v=t[n][k]
            if k in WIDTH:
                a=words(v)
                while a:
                    r=a.pop(0)
                    if not r:continue
                    p=refs[r];seed(p);w,=words(t[p][WIDTH[k]])
                    if w>len(a):raise ValueError('bad '+k)
                    del a[:w]
            elif k in ('qcom,bcm-voters','interrupt-parent','wakeup-parent') or k.endswith('-supply'):
                for r in words(v):seed(refs[r])
    while todo:
        n=todo.pop();v=t[n]
        keep(n,BASIC.split())
        if n!='/':seed(n.rsplit('/',1)[0] or '/')
        keep(n,['interrupt-parent'])
        if n in (H,Y):
            keep(n,list(WIDTH)+'clock-names reset-names interconnect-names phy-names dma-coherent interrupts lanes-per-direction'.split())
            keep(n,[k for k in v if k.endswith('-supply') or k.endswith('-max-microamp')])
        if n==R:keep(n,'qcom,tcs-offset qcom,drv-id qcom,tcs-config label interrupts power-domains'.split())
        if n==R+'/bcm-voter':keep(n,['qcom,tcs-wait'])
        if n==U:keep(n,['vdda12-supply'])
        if n.startswith('/clocks/') or n.endswith('/clock-controller') or n==G:keep(n,['clocks','power-domains'])
        keep(n,['qcom,bcm-voters'])
        if '/regulators-' in n:keep(n,[k for k in v if k.startswith('regulator-') or k.endswith('-supply')])
        if n==T:
            keep(n,['gpio-ranges','gpio-reserved-ranges','interrupts'])
            if 'gpio-ranges' in v:
                a=words(v['gpio-ranges'])
                if len(a)%4:raise ValueError('gpio-ranges')
                for r in a[::4]:seed(refs[r])
    graph['/'].discard('compatible')
    o=['/dts-v1/;','/* Public board supplier projection; underlying DT source licenses apply. */']
    def emit(n,d):
        pad='\t'*d;o.append(pad+('/' if n=='/' else n.rsplit('/',1)[1])+' {')
        if n=='/':o.append(pad+'\tcompatible = "shioos,ylp-ufs-supplier-contract";')
        for k in sorted(graph[n]):
            b=t[n][k];o.append(pad+'\t'+k+(' = ['+b.hex(' ')+']' if b else '')+';')
        for c in sorted(k for k in graph if k!='/' and (k.rsplit('/',1)[0] or '/')==n):emit(c,d+1)
        o.append(pad+'};')
    emit('/',0);return '\n'.join(o)+'\n',len(graph),sum(map(len,graph.values()))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('m29_generator',type=P.Path);a.add_argument('public_dtb',type=P.Path);a.add_argument('output',type=P.Path);v=a.parse_args()
    reader=runpy.run_path(str(v.m29_generator))['props']
    s,n,k=generate(reader(v.public_dtb.read_bytes()));src=v.output.with_suffix('.dts');src.write_text(s)
    subprocess.run(['dtc','-q','-I','dts','-O','dtb','-o',v.output,src],check=True)
    print(n,'nodes',k,'properties plus root compatible',hashlib.sha256(v.output.read_bytes()).hexdigest())

