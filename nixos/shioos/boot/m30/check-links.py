#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host-side check of later bind-time relationships not exercised by prepare()."""
import argparse,pathlib,subprocess
R='/soc@0/rsc@18900000'; BANK=R+'/regulators-1';L=BANK+'/ldo1'; H='/soc@0/ufs@1d84000';Y='/soc@0/phy@1d80000';U='/soc@0/phy@88e3000';G='/soc@0/clock-controller@100000';T='/soc@0/pinctrl@f100000';DIV='/clocks/bi-tcxo-div2'
def validate(f):
    def get(n,k,t='u'):
        return subprocess.check_output(['fdtget','-t',t,f,n,k],text=True).strip()
    def nums(n,k):return tuple(map(int,get(n,k).split()))
    def ref(n):return nums(n,'phandle')[0]
    def need(check,label):
        if not check:raise ValueError(label)
    need(get(BANK,'qcom,pmic-id','s')=='D_E0','L1D regulator bank ID')
    need((get(L,'regulator-name','s'),nums(L,'regulator-min-microvolt'),nums(L,'regulator-max-microvolt'))==('pmh0110_d_l1',(1200000,),(1256000,)),'L1D regulator constraint')
    for n,k in [(Y,'vdda-pll-supply'),(U,'vdda12-supply')]:need(nums(n,k)==(ref(L),),'shared L1D consumer')
    for n,keys in [(BANK,('vdd-l1-supply',)),(L,('vin-supply','regulator-always-on','regulator-boot-on','regulator-force-boot-off'))]:
        present=subprocess.check_output(['fdtget','-p',f,n],text=True).splitlines()
        need(not set(present).intersection(keys),'unsupported regulator flags')
    need(nums(R,'qcom,drv-id')==(2,) and nums(R,'qcom,tcs-offset')==(0xd00,),'RSC metadata')
    need(nums(H,'reset-gpios')==(ref(T),217,1) and nums(T,'#gpio-cells')==(2,),'reset GPIO')
    need(nums(H,'resets')==(ref(G),25) and nums(Y,'resets')==(ref(H),0),'reset hierarchy')
    need(nums(G,'clocks')[0]==ref(DIV) and nums(DIV,'clock-mult')==(1,) and nums(DIV,'clock-div')==(2,) and nums(DIV,'clocks')==(ref(R+'/clock-controller'),0),'fixed-factor clock parent')
    print('Static regulator, shared rail, reset, RPMh and divider relationships match; no driver callbacks ran.')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('control',type=pathlib.Path);v=a.parse_args()
    if not v.control.is_file():raise ValueError('regular file required')
    validate(v.control)

