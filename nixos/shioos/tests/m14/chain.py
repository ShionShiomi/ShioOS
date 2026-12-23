"""Select the fixed official generic NixOS early boot for M11's graphical probe."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D.parent / 'm13'))
from verify import BOOT_SHA, CLEAN, FIRMWARE_SHA, GEN, INITRD_SHA, KERNEL_SHA, need, regular, sha
sys.path.insert(0, str(D.parent / 'm6'))
import verify_guest as graphics

ENTRY = 'shioos-test.conf'
LOADER = 'default ' + ENTRY + '\ntimeout 0\neditor no\n'
FILES = {'EFI/BOOT/BOOTAA64.EFI': BOOT_SHA, 'EFI/ShioTest/Image': KERNEL_SHA,
         'EFI/ShioTest/initrd': INITRD_SHA}


def boot_line(generation):
    need(GEN.fullmatch(generation), 'not the intended ShioOS generation')
    return ' '.join(('console=ttyAMA0,115200n8', 'root=LABEL=YLP-ROOTFS', 'rootfstype=ext4', 'rw', 'rd.fstab=no',
        'init='+generation+'/init', 'systemd.show_status=1', 'systemd.unit=kernel-command-line.target',
        'systemd.mask=serial-getty@ttyAMA0.service', 'systemd.mask=getty@tty1.service',
        'systemd.run_success_action=poweroff', 'systemd.run_failure_action=poweroff',
        'systemd.journald.forward_to_console=1', 'systemd.mount-extra=/dev/vdb:/mnt/shio-m6:ext4:ro,nosuid,nodev',
        'systemd.run=/mnt/shio-m6/stage1-entry.sh', 'shio_m10_shell_clock=1'))


def entry_text(generation):
    return ('title ShioOS generic ARM64 graphical boot acceptance\n'
            'linux /EFI/ShioTest/Image\ninitrd /EFI/ShioTest/initrd\noptions '+boot_line(generation)+'\n')


def prepare(directory, generation, kernel, initrd, bootmgr):
    need(not directory.exists() and not directory.is_symlink(), 'boot directory already exists')
    items = dict(zip(FILES, (bootmgr, kernel, initrd), strict=True))
    for name, src in items.items():
        regular(src)
        need(sha(src) == FILES[name], 'unknown official boot asset')
    opts = entry_text(generation)
    for name, src in items.items():
        dest = directory / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        dest.chmod(0o444)
    (directory/'loader/entries').mkdir(parents=True)
    (directory/'loader/loader.conf').write_text(LOADER)
    (directory/'loader/entries'/ENTRY).write_text(opts)


class Boot:
    def __init__(self, generation, initrd, firmware=None, esp=None, root_sha=None):
        self.generation, self.initrd, self.firmware, self.esp = generation, initrd, firmware, esp
        self.mode = 'uefi' if firmware is not None else 'direct-initrd'
        self.root_sha = root_sha
        need((firmware is None) == (esp is None), 'UEFI requires both its firmware and boot directory')
        boot_line(generation)

    def validate(self, args):
        for p in (args.kernel, self.initrd, args.rootfs, args.payload):
            regular(p)
        need(args.m10_shell_clock and not (args.gles_control or args.console_control or args.compact or
             args.m10_early or args.m10_profile), 'M14 accepts only the isolated standard graphical route')
        need(sha(args.kernel)==KERNEL_SHA and sha(self.initrd)==INITRD_SHA, 'wrong official kernel/initrd pair')
        need(args.rootfs.stat().st_mode & 0o222 == 0 and args.payload.stat().st_mode & 0o222 == 0,
             'guest base and sidecar must be read-only host files')
        if self.root_sha:
            need(re.fullmatch(r'[0-9a-f]{64}', self.root_sha) and sha(args.rootfs)==self.root_sha, 'unexpected B fixture bytes')
        if self.mode == 'uefi':
            regular(self.firmware)
            need(sha(self.firmware)==FIRMWARE_SHA, 'wrong generic EDK II image')
            need(self.esp.is_dir() and not self.esp.is_symlink(), 'expected a fresh virtual FAT directory')
            need(',' not in str(self.esp.resolve()) and '\n' not in str(self.esp.resolve()), 'bad virtual FAT directory')
            things = list(self.esp.rglob('*'))
            need(len(things) <= 12 and not any(p.is_symlink() for p in things), 'unknown virtual FAT member')
            need({p.relative_to(self.esp).as_posix() for p in things if p.is_file()} ==
                 set(FILES)|{'loader/loader.conf', 'loader/entries/'+ENTRY}, 'unknown virtual FAT file set')
            for name, required in FILES.items():
                need(sha(self.esp/name)==required, 'virtual FAT boot asset changed')
            configs = {'loader/loader.conf': LOADER, 'loader/entries/'+ENTRY: entry_text(self.generation)}
            for name, expected in configs.items():
                cfg=self.esp/name
                need(cfg.stat().st_size<4096 and cfg.read_text()==expected, 'unexpected generic boot configuration')

    def qemu_args(self, kernel):
        if self.mode == 'direct-initrd':
            return ['-kernel', regular(kernel), '-initrd', regular(self.initrd), '-append', boot_line(self.generation)]
        # EDK II and systemd-boot actually supply the payload in this path.
        return ['-bios', regular(self.firmware), '-drive', 'if=none,format=raw,readonly=on,id=m14esp,file=fat:ro:'+str(self.esp.resolve(strict=True)),
                '-device', 'virtio-blk-pci,drive=m14esp,bootindex=1']

    def verify_serial(self, raw, *, end=True):
        raw = CLEAN.sub('', raw).replace('\r', '\n')
        p = lambda expr: next((i for i, x in enumerate(raw.splitlines()) if re.search(expr, x)), None)
        gen = re.escape(self.generation)
        stages = [
            ('kernel-initramfs', r'Unpacking initramfs|Freeing initrd memory'),
            ('running-in-initrd', r'systemd\[1\]: Running in initrd\.'),
            ('root-mounted', r'systemd\[1\]: Mounted /sysroot\.'),
            ('stock-initrd-defers-activation', r'initrd-nixos-activation-start\[\d+\]: '+gen+r'/init is not a NixOS system - not activating'),
            ('actual-switch-root', r'systemd\[1\]: Switching root\.'),
            ('stage2-native-banner', r'<<< NixOS Stage 2 >>>'),
            ('stage2-generation', r'booting system configuration '+gen),
            ('same-active-generation', r'M14_STAGE2='+gen+r' root=YLP-ROOTFS kernel=6\.18\.68 isolation=lo'),
            ('guest-boot-mode',r'M14_BOOT_MODE='+re.escape(self.mode)+r'(?:\s|$)'),
        ]
        if end:
            stages += [('board-pre', r'M11_BOARD_MODULES=\{[^\n]+"phase":"pre"'),
                       ('active-desktop-and-mcp', r'SHIO_M6_EVIDENCE=\{'),
                       ('capture-window', r'SHIO_M6_CAPTURE=window'),
                       ('board-post', r'M11_BOARD_MODULES=\{[^\n]+"phase":"post"'),
                       ('clean-graphical-check', r'SHIO_M6_RETURN=0(?:\s|$)'),
                       ('multi-user-target-active', r'M14_COMPLETE=multi-user-active'),
                       ('clean-guest-powerdown', r'reboot: Power down')]
        before=-1
        times={}
        for tag,expr in stages:
            i=p(expr)
            need(i is not None and i>before, 'missing or out-of-order '+tag)
            line=raw.splitlines()[i]
            # The Stage-2 banner is a standalone printf, not a printk.
            m=re.match(r'\[\s*(\d+\.\d+)\]',line)
            times[tag]=float(m[1]) if m else None
            before=i
        block=p(r'EXT4-fs \(vda\): mounted filesystem')
        need(block is not None and p(stages[1][1]) < block < p(stages[4][1]), 'no early ext4 device')
        need('Kernel command line:' in raw and boot_line(self.generation) in raw, 'root or generation boot options missing')
        selected = re.findall(r'M13_EFI_ENTRY=([^\s]+)',raw)
        if self.mode=='uefi':
            need(selected==[ENTRY] and ('efi: EFI v2.7 by Debian distribution of EDK II' in raw), 'standard UEFI entry unverified')
        else:
            need(not selected, 'unexpected UEFI path')
        return dict(mode=self.mode, actual_stock_initrd=True, mount_label='YLP-ROOTFS', active_device='virtio /dev/vda',
                    genuine_generation=self.generation, switch_root=True, guest_events=[x for x,_ in stages],
                    guest_monotonic_seconds=times, efi_bls_entry=selected[0] if selected else None,
                    rootfs_phase_template='generic VM only; no product or board boot assumptions',
                    clean_guest_shutdown=end, hardware_verified=False)


def replay(args):
    # Re-read the original scanout files and the actual same-run serial, not a
    # screenshot crop or a prior milestone's already-normalized result.
    sys.path.insert(0,str(D.parent/'m10'))
    from replay_clock import replay as desktop_replay
    need(GEN.fullmatch(args.generation),'not the intended replay generation')
    firmware, esp = (Path('/unused'),Path('/unused')) if args.boot_mode=='uefi' else (None,None)
    boot=Boot(args.generation,Path('/unused'),firmware,esp)
    raw=graphics.log_text(args.serial)
    stage=boot.verify_serial(raw)
    desk=desktop_replay(args.host,args.serial,args.frames,args.rootfs,None)
    need(desk['m11_board'] and desk['m11_native_display'] and desk['mcp_tool_calls']==3,
         'missing same-boot board or desktop proof')
    original=json.loads(args.host.read_text())
    if 'm14_stage1' in original:
        need(original['m14_stage1']==stage,'host and serial disagree about the actual boot generation')
    need(desk['rootfs_sha256']==original['rootfs_sha256'],'host and replay root digest differ')
    return dict(full_generic_stack_verified=True,early_boot=stage,desktop_and_board=desk,
                rootfs_sha256=desk['rootfs_sha256'],ordinary_uid=desk['ordinary_uid'],
                boot_mode=args.boot_mode,hardware_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    cmd=p.add_subparsers(dest='mode',required=True)
    e=cmd.add_parser('prepare-efi')
    for k in ('directory','kernel','initrd','bootmgr'):
        e.add_argument('--'+k,type=Path,required=True)
    e.add_argument('--generation',required=True)
    r=cmd.add_parser('run')
    for k in ('qemu','kernel','initrd','rootfs','payload','serial','evidence','keep-scanout'):
        r.add_argument('--'+k,type=Path,required=True)
    for k in ('firmware','esp'):
        r.add_argument('--'+k,type=Path)
    r.add_argument('--generation',required=True)
    r.add_argument('--expected-root-sha')
    r.add_argument('--timeout',type=int,default=570)
    q=cmd.add_parser('replay')
    for k in ('host','serial','frames','rootfs','output'):
        q.add_argument('--'+k,type=Path,required=True)
    q.add_argument('--generation',required=True)
    q.add_argument('--boot-mode',choices=('uefi','direct-initrd'),required=True)
    args=p.parse_args()
    try:
        if args.mode=='prepare-efi':
            prepare(args.directory,args.generation,args.kernel,args.initrd,args.bootmgr)
        elif args.mode=='replay':
            result=replay(args)
            with args.output.open('x') as f: json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
            print(json.dumps(result,sort_keys=True))
        else:
            b=Boot(args.generation,args.initrd,args.firmware,args.esp,args.expected_root_sha)
            args.qemu_data_dir=[]
            args.vcpus=6
            args.m10_shell_clock=True
            args.m10_early=args.m10_profile=args.compact=args.console_control=args.gles_control=False
            try:
                graphics.run(args,standard_boot=b)
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
                if args.serial.is_file() and not args.serial.is_symlink():
                    try:
                        trace=b.verify_serial(graphics.log_text(args.serial),end=False)
                        incomplete=args.evidence.with_name(args.evidence.name+'.early-root-only.json')
                        inputs = {x.resolve() for x in (args.rootfs, args.payload, args.kernel, args.initrd, args.serial, args.evidence)}
                        need(incomplete.resolve() not in inputs,'partial result overlaps input')
                        with incomplete.open('x') as f: json.dump(trace,f,indent=2,sort_keys=True);f.write('\n')
                    except (ValueError,OSError):
                        pass
                raise
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as err:
        print(type(err).__name__+': '+str(err).split('\n',1)[0],file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    sys.exit(main())
