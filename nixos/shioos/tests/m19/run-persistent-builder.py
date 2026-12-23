"""Run the actual offline standard ARM64 builder using a durable private ext4 store."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import stat
import subprocess
import time

HERE=Path(__file__).resolve().parent
LIVE="773b45aabce9f6a5186c688a46f36cce1f402cad057921c179cadcaa8886139a"
KERNEL="ea1834eb3bba3b249f11e837572885e23ca0e7de331999e985c96fbdac9c9043"
INITRD="05feb3bebf63f95502b3a18eba725da052013cf4810fc9ed37b69ad034e2f297"
SYSTEM=re.compile(r"/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+\Z")
STORE=re.compile(r"/nix/store/[a-z0-9]{32}-[A-Za-z0-9._+-]+\Z")
H=re.compile(r"[0-9a-f]{64}\Z")
OUTPUTS={
    "generation":"/result/generation",
    "generated-store.export":"/result/generated-store.export",
    "generated-paths":"/result/generated-paths",
    "READY.SHA256":"/result/READY.SHA256",
    "persistent-progress.txt":"/progress",
    "persistent-return.txt":"/exit",
    "persistent-native-generation.txt":"/native-generation",
    "persisted-input-lock.json":"/input-lock.json",
}
VOLUME_BYTES=1536*2**20
GRACE=90


def check(ok, msg):
    if not ok: raise ValueError(msg)


def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def path(p,ro=False):
    check(p.is_file() and not p.is_symlink()
          and not re.search(r"[\s,]",str(p.resolve())),"inputs are regular local files only")
    if ro: check(not p.stat().st_mode&0o222,"writable base input")
    return p.resolve(strict=True)


def pure_new(p):
    check(p.is_absolute() and not p.exists() and not p.is_symlink()
          and not re.search(r"[\s,]",str(p)) and p.parent.resolve(strict=True)==p.parent,
          "use a new ordinary absolute output path")


def sha_sidecar(p, pin):
    try:
        return {"sha256":sha(p),"bytes":p.stat().st_size,"known_hash":pin}
    except OSError as e:
        raise ValueError("could not read exact pinned asset") from e


def live_options(grub,kernel,initrd):
    lines=grub.read_text().splitlines()
    for i, line in enumerate(lines):
        x=shlex.split(line)
        if len(x)>2 and x[0]=="linux" and x[1].endswith("/"+kernel.parent.name+"/Image"):
            if not any("initrd" in y and initrd.parent.name in y for y in lines[i+1:i+7]): continue
            args=[y for y in x[2:] if not y.startswith(("$","console=","quiet","splash"))]
            check(not any(re.search(r"\s|[\"']",z) for z in args),"unexpected official boot arguments")
            return args
    raise ValueError("the public GRUB menu did not pair the official initrd and kernel")


def ext4(mkfs,dst,mb,label,root=None):
    pure_new(dst)
    with dst.open("xb") as f:f.truncate(mb*2**20)
    args=[str(mkfs),"-q","-L",label]
    if root is not None: args+=["-d",str(root)]
    subprocess.run([*args,str(dst)],stdin=subprocess.DEVNULL,check=True,timeout=50)


class Monitor:
    """Only QEMU's standard local capability negotiation and power button."""
    def __init__(self,process):
        self.proc=process
        self.buf=b""
        self.seq=0
        check("QMP" in self.receive(12),"missing QEMU capability greeting")
        self.request("qmp_capabilities")

    def receive(self, seconds):
        deadline=time.monotonic()+seconds
        fd=self.proc.stdout.fileno()
        while b"\n" not in self.buf:
            remaining=deadline-time.monotonic()
            check(remaining>0 and select.select([fd],[],[],remaining)[0],"QMP timed out")
            b=os.read(fd,16384)
            check(b,"QMP monitor disconnected")
            self.buf+=b
            check(len(self.buf)<=262144,"unexpected QMP response size")
        first,self.buf=self.buf.split(b"\n",1)
        return json.loads(first)

    def request(self, command):
        check(command in {"qmp_capabilities","system_powerdown"},"unsupported builder QMP operation")
        self.seq+=1
        msg={"execute":command,"id":self.seq}
        self.proc.stdin.write((json.dumps(msg)+"\n").encode("ascii"))
        self.proc.stdin.flush()
        for _ in range(16):
            response=self.receive(8)
            if response.get("id")==self.seq:
                check("return" in response,"QMP power request rejected")
                return
        raise ValueError("no response for standard QMP power operation")


def boot(cmd,r,budget):
    started=time.monotonic()
    deadline=False
    power_button=False
    forced=False
    monitor_ready=False
    with (r/"host-private.log").open("xb") as err:
        p=subprocess.Popen([*cmd,"-qmp","stdio"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
        try:
            monitor=Monitor(p)
            monitor_ready=True
            try:
                p.wait(timeout=budget)
            except subprocess.TimeoutExpired:
                deadline=True
                try:
                    monitor.request("system_powerdown")
                    power_button=True
                except (OSError,ValueError): pass
                try: p.wait(timeout=GRACE)
                except subprocess.TimeoutExpired:
                    forced=True
                    p.terminate()
                    try: p.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(timeout=15)
        except (OSError,ValueError):
            if p.poll() is None:
                forced=True
                p.terminate()
                try:p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=10)
        finally:
            if p.stdin: p.stdin.close()
            if p.stdout: p.stdout.close()
    return {"qemu_rc":p.returncode,"qmp_negotiated":monitor_ready,
            "host_elapsed_seconds":round(time.monotonic()-started,3),"budget_seconds":budget,
            "deadline_reached":deadline,"graceful_QMP_power_requested":power_button,
            "forced_stop":forced}


def dump(debugfs,volume,remote,local):
    check(re.fullmatch(r"/(?:result/)?[a-zA-Z0-9_.-]+",remote),"invalid controlled report path")
    check(not local.exists() and not local.is_symlink(),"destination must be new")
    subprocess.run([str(debugfs),"-R",f"dump {remote} {local}",str(volume)],
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                   timeout=120)


def inspect_persistent(r,debugfs,fsck,volume,lock):
    q=subprocess.run([str(fsck),"-f","-n",str(volume)],check=False,stdin=subprocess.DEVNULL,
                     capture_output=True,text=True,timeout=180)
    (r/"durable-ext4-fsck-private.txt").write_text(q.stdout+q.stderr)
    for filename,guest in OUTPUTS.items():
        dump(debugfs,volume,guest,r/filename)
    present={f:(r/f).is_file() and (r/f).stat().st_size>0 for f in OUTPUTS}
    check(not present["persisted-input-lock.json"] or json.loads((r/"persisted-input-lock.json").read_text())==lock,
          "persistent volume no longer matches the inputs")
    return {"read_only_e2fsck_rc":q.returncode,"durable_outputs_present":present}


def verify_ready(r,expected):
    names={"generation","generated-store.export","generated-paths"}
    sha_file=r/"READY.SHA256"
    if not sha_file.is_file():return None
    check(sha_file.stat().st_size<4096,"invalid result checksum list")
    hashes={}
    for line in sha_file.read_text().splitlines():
        h,n=line.split(maxsplit=1)
        check(n in names and n not in hashes and H.fullmatch(h),"unexpected result checksum")
        p=path(r/n)
        check(sha(p)==h,"durable result checksum mismatch")
        hashes[n]=h
    check(set(hashes)==names,"incomplete durable export")
    check((r/"generation").read_text().strip()==expected,"wrong native toplevel")
    entries=(r/"generated-paths").read_text().splitlines()
    check(1<=len(entries)<=4000 and len(entries)==len(set(entries)) and expected in entries
          and all(STORE.fullmatch(x) for x in entries),"unexpected or incomplete native export index")
    return {"generation":expected,"NAR_sha256":hashes["generated-store.export"],
            "NAR_bytes":(r/"generated-store.export").stat().st_size,"arch_results":len(entries),
            "immutable_output_files":hashes}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("qemu","mkfs","debugfs","e2fsck","iso","grub","kernel","initrd","frozen","warm",
              "database","schema","drv","drv-sha","generation","persistent","out"):
        ap.add_argument("--"+n,required=True,type=Path)
    ap.add_argument("--timeout",type=int,default=2100)
    ap.add_argument("--vcpus",type=int,default=6)
    ap.add_argument("--memory",type=int,default=4096)
    ap.add_argument("--cpu-set")
    ap.add_argument("--resume",action="store_true")
    ap.add_argument("--inspect-only",action="store_true")
    a=ap.parse_args()
    check(480<=a.timeout<=2700 and 2<=a.vcpus<=7 and 2816<=a.memory<=5632,"unsafe unbounded resource settings")
    if a.cpu_set:check(re.fullmatch(r"[0-9,\-]+",a.cpu_set),"not a simple CPU affinity mask")
    for k in ("qemu","mkfs","debugfs","e2fsck","iso","grub","kernel","initrd","frozen","warm",
              "database","schema","drv","drv_sha","generation"):
        setattr(a,k,path(getattr(a,k),ro=k in {"frozen","warm"}))
    boot_assets={}
    for n,want in (("iso",LIVE),("kernel",KERNEL),("initrd",INITRD)):
        p=getattr(a,n)
        boot_assets[n]=sha_sidecar(p,want)
        check(boot_assets[n]["sha256"]==want,"wrong fixed public ARM64 boot asset")
    for x in (a.frozen,a.warm):
        with x.open("rb") as f:check(f.read(4)==b"hsqs" and x.stat().st_size%512==0,"not a pinned raw squashfs lower")
    gen=a.generation.read_text().strip()
    drv=a.drv.read_text().strip()
    drv_sha=a.drv_sha.read_text().strip()
    check(SYSTEM.fullmatch(gen) and drv.endswith(".drv") and SYSTEM.fullmatch(drv[:-4])
          and H.fullmatch(drv_sha),"invalid fixed system derivation/output")
    check(0<a.database.stat().st_size<32*2**20 and re.fullmatch(r"[0-9]{1,2}\n?",a.schema.read_text()),
          "not the validated private Nix state seed")
    r=a.out
    pure_new(r)
    r.mkdir(mode=0o700)
    lock={"schema":"shioos.m19.durable-nix-state.v1","official_generic_boot":boot_assets,
          "frozen_lower_sha256":sha(a.frozen),"warm_lower_sha256":sha(a.warm),
          "seed_registry_sha256":sha(a.database),"seed_schema_sha256":sha(a.schema),
          "target_drv":drv,"target_drv_sha256":drv_sha,"target_output":gen,
          "network":False,"cold_host_ADB_or_tablet_used":False}
    lock_path=a.persistent.with_suffix(".input-lock.json")
    check(not a.inspect_only or a.resume,"read-only recovery requires an existing declared volume")
    if a.resume:
        volume=path(a.persistent)
        check(volume.stat().st_size==VOLUME_BYTES and not volume.stat().st_mode&0o077
              and json.loads(path(lock_path).read_text())==lock,"do not reuse a different mutable data volume")
    else:
        pure_new(a.persistent)
        pure_new(lock_path)
        ext4(a.mkfs,a.persistent,VOLUME_BYTES//2**20,"SHIO-M19-PERSIST")
        a.persistent.chmod(0o600)
        lock_path.write_text(json.dumps(lock,sort_keys=True,indent=2)+"\n")
        lock_path.chmod(0o444)
        volume=a.persistent
    if a.inspect_only:
        state=inspect_persistent(r,a.debugfs,a.e2fsck,volume,lock)
        result=verify_ready(r,gen)
        receipt={"scope":"offline read-only recovery of the declared generic build volume",
            "input_digests":lock,**state,"verified_native_result":result,
            "usable_generation":state["read_only_e2fsck_rc"]==0 and result is not None,
            "clean_poweroff":None,"actual_B_VM_tested":False,"hardware_verified":False}
        (r/"builder.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
        print(json.dumps(receipt,sort_keys=True))
        if not receipt["usable_generation"]:raise SystemExit(1)
        return
    config=r/"config"
    config.mkdir(mode=0o755)
    for file,name in ((HERE/"guest-persistent-builder.sh","build.sh"),(a.database,"db.sqlite"),
                      (a.schema,"schema"),(a.drv,"system.drv-path"),(a.generation,"system.out-path"),
                      (a.drv_sha,"system.drv-sha256"),(lock_path,"input-lock.json")):
        shutil.copyfile(file,config/name)
        (config/name).chmod(0o555 if name=="build.sh" else 0o444)
    (config/"build-jobs").write_text(str(a.vcpus)+"\n")
    (config/"SHA256SUMS").write_text("".join(f"{sha(p)}  {p.name}\n" for p in sorted(config.iterdir())))
    c_image=r/"generic-config.ext4"
    ext4(a.mkfs,c_image,64,"SHIO-M19-CONFIG",config)
    c_image.chmod(0o444)
    shell=("export PATH=/run/current-system/sw/bin:/bin; install -d -m 0755 /mnt/shio-m19-config && "
           "mount -t ext4 -o ro,nodev,nosuid LABEL=SHIO-M19-CONFIG /mnt/shio-m19-config && "
           "/mnt/shio-m19-config/build.sh")
    options=live_options(a.grub,a.kernel,a.initrd)+[
        "console=ttyAMA0,115200n8","systemd.show_status=1","systemd.mask=serial-getty@ttyAMA0.service",
        "systemd.mask=getty.target","systemd.mask=getty@tty1.service","systemd.mask=sshd.service",
        "systemd.mask=systemd-timesyncd.service","systemd.unit=kernel-command-line.target",
        "systemd.run_success_action=poweroff","systemd.run_failure_action=poweroff",
        'systemd.run="/bin/sh -c \'%s\'"'%shell,
    ]
    serial=r/"serial-private.txt"
    cmd=[str(a.qemu),"-no-user-config","-nodefaults","-machine","virt","-accel","tcg",
         "-cpu","max","-smp",str(a.vcpus),"-m",str(a.memory),"-display","none","-monitor","none",
         "-serial","file:"+str(serial),"-nic","none","-no-reboot",
         "-kernel",str(a.kernel),"-initrd",str(a.initrd),"-append"," ".join(options)]
    inputs=[("live",a.iso,True),("config",c_image,True),("builddata",volume,False),
            ("frozen",a.frozen,True),("warmed",a.warm,True)]
    for dev,file,ro in inputs:
        cmd+=["-drive",f"if=none,format=raw,readonly={'on' if ro else 'off'},id={dev},file={file}",
              "-device","virtio-blk-pci,drive="+dev]
    if a.cpu_set:cmd=["taskset","-c",a.cpu_set,*cmd]
    initial_config=sha(c_image)
    receipt=boot(cmd,r,a.timeout)
    body=serial.read_text(errors="replace") if serial.is_file() else ""
    states=re.findall(r"M19_PHASE=([a-z0-9-]+)",body)
    returns=re.findall(r"M19_RETURN=([0-9]+)",body)
    receipt.update({"scope":"supported generic ARM64 QEMU cloud builder only","run_reused_volume":a.resume,
        "memory_mib":a.memory,"vcpus":a.vcpus,"network":False,
        "readonly_block_lower_observed":"M19_LOWER=readonly-squashfs-block" in body,
        "registered_exact_drv":"M19_REGISTRY=checked-exact-native-derivation" in body,
        "clean_poweroff":"reboot: Power down" in body,
        "actual_last_build_phase":states[-1] if states else None,
        "guest_result":int(returns[-1]) if returns else None,
        "build_activities_started":len(set(re.findall(r": building '/nix/store/([^']+\.drv)'",body))),
        "native_generation_measured":"M19_PHASE=native-generation-verified" in body,
        "input_digests":lock,"bare_ext4_stage2_verified":False,"hardware_verified":False})
    result=None
    try:
        state=inspect_persistent(r,a.debugfs,a.e2fsck,volume,lock)
        receipt.update(state)
        receipt["immutable_lower_by_hash"]=(sha(c_image)==initial_config and
             sha(a.frozen)==lock["frozen_lower_sha256"] and sha(a.warm)==lock["warm_lower_sha256"]
             and all(sha(getattr(a,n))==x["sha256"] for n,x in boot_assets.items()))
        result=verify_ready(r,gen)
        receipt["verified_native_result"]=result
        receipt["usable_generation"]=(receipt["registered_exact_drv"] and receipt["readonly_block_lower_observed"]
             and receipt["immutable_lower_by_hash"] and state["read_only_e2fsck_rc"]==0
             and receipt["native_generation_measured"] and result is not None)
    except (ValueError,OSError,subprocess.SubprocessError) as e:
        receipt["usable_generation"]=False
        receipt["durability_check_error"]=f"{type(e).__name__}: {str(e)[:220]}"
    (r/"builder.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:receipt.get(k) for k in ("qemu_rc","deadline_reached","native_generation_measured",
           "host_elapsed_seconds","actual_last_build_phase","readonly_block_lower_observed","guest_result",
           "build_activities_started","clean_poweroff","usable_generation","durability_check_error")},sort_keys=True))
    if not receipt["usable_generation"]:raise SystemExit(1)


if __name__=="__main__":
    main()
