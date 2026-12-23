"""Compose an ordinary BLS entry for the read-only generic QEMU virtual FAT only."""
import argparse
from pathlib import Path
import shutil
from verify import KERNEL_SHA,INITRD_SHA,BOOT_SHA,cmdline,need,regular,sha



def assemble(directory,kernel,initrd,bootmgr,generation):
    need(not directory.exists() and not directory.is_symlink(),"target directory already exists")
    for p,h in ((kernel,KERNEL_SHA),(initrd,INITRD_SHA),(bootmgr,BOOT_SHA)):
        regular(p)
        need(sha(p)==h,"unverified UEFI stage asset")
    options=cmdline(generation)
    dirs=(directory/"EFI"/"BOOT",directory/"EFI"/"ShioTest",directory/"loader"/"entries")
    for p in dirs:
        p.mkdir(parents=True)
    entries={
       dirs[0]/"BOOTAA64.EFI":bootmgr,
       dirs[1]/"Image":kernel,
       dirs[1]/"initrd":initrd,
    }
    for dest,src in entries.items():
        shutil.copyfile(src,dest)
        dest.chmod(0o444)
    (directory/"loader"/"loader.conf").write_text("default shioos-test.conf\ntimeout 0\neditor no\n")
    (dirs[2]/"shioos-test.conf").write_text(
       "title ShioOS generic ARM64 QEMU test (not tablet)\n"
       "linux /EFI/ShioTest/Image\ninitrd /EFI/ShioTest/initrd\noptions "+options+"\n"
    )


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("directory","kernel","initrd","bootmgr"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--generation",required=True)
    a=p.parse_args()
    assemble(a.directory,a.kernel,a.initrd,a.bootmgr,a.generation)
