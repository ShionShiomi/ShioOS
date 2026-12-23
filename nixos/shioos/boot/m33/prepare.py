#!/usr/bin/env python3
"""Install an opt-in kernel adapter into a verified prepared v7.4 workspace."""
import hashlib, pathlib, sys
def check(b, want):
    if hashlib.sha256(b).hexdigest()!=want:raise SystemExit("source digest mismatch")
def rewrite(p, before, after):
    s=p.read_text()
    if s.count(before)!=1:raise SystemExit("unexpected source context")
    p.write_text(s.replace(before,after))
if len(sys.argv)!=4:raise SystemExit("usage: prepare.py KERNEL_SOURCE BOARD_SOURCE DTC_1.7.2_CHECK_C")
src,up,checkfile=map(pathlib.Path,sys.argv[1:]); here=pathlib.Path(__file__).parent
k=src/"arch/arm64/kernel"; op=src/"arch/arm64/Kconfig.platforms"
for path,digest in ((k/"setup.c","6696dbcc6e97ac56975d5ce83e19ce2b9bbb1330dc963b7bee591278e09c397a"),(k/"Makefile","b91c3708b1a253dcbcc7f2603ffd77e881e2911024e49eaef104ac2978fa4ef7"),(op,"542d97016d38a3073ce1d393c42dd1d4ffd6dc03d66e662b041e1901718f1dde")):check(path.read_bytes(),digest)
lines=(up/"u-boot/patches/0005-ylp-arm64-entry-and-fdt.patch").read_bytes().splitlines(keepends=True);first=lines.index(b"+++ b/drivers/ufs/ylp_compose.h\n")+2;header=b"".join(x[1:] for x in lines[first:first+219]);check(header,"532ca4c1afb7d7ce35a64a94ae49a09307d007e26de9138875f762f4cf46ed46")
checker=checkfile.read_bytes();check(checker,"17475451c6fece9b27097b3a3709540299e2316ca33a1c37605b97230ff31c7e")
for n,b in {"ylp_compose.h":header,"ylp_checked.c":(here/"ylp_checked.c").read_bytes(),"ylp_entry.c":(here/"ylp_entry.c").read_bytes(),"ylp_board.S":(here/"ylp_board.S").read_bytes(),"ylp_dtc_full.inc":checker,"ylp_fdt_check.c":b'#include <linux/libfdt_env.h>\n#include "ylp_dtc_full.inc"\n'}.items():
    with (k/n).open("xb") as f:f.write(b)
with (k/"Makefile").open("a") as f:f.write("""
# ShioOS explicit board composition; compile DTB first.
obj-$(CONFIG_SHIO_YLP_NATIVE_FDT) += ylp_checked.o ylp_entry.o ylp_board.o ylp_fdt_check.o
$(obj)/ylp_board.o: arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb
CFLAGS_ylp_fdt_check.o := -I $(srctree)/scripts/dtc/libfdt
""")
rewrite(op,"\nconfig ARCH_REALTEK\n","""
config SHIO_YLP_NATIVE_FDT
	bool "Experimental HONOR YLP-W00 VB standard Linux entry FDT composition"
	depends on ARCH_QCOM && OF_FLATTREE && LIBFDT
	default n
	help
	  Build the public YLP-W00 VB board description into Linux. At
	  standard ARM64 kernel entry, compose ONLY if the incoming live
	  firmware tree passes the author's exact board and reservation
	  contract. Halt on any rejection. No bootloader policy changes,
	  no fallback for an unrecognized board. Not a deployment method.

config ARCH_REALTEK
""")
rewrite(k/"setup.c","static void __init setup_machine_fdt(phys_addr_t dt_phys)\n",
"""#ifdef CONFIG_SHIO_YLP_NATIVE_FDT
int __init shio_ylp_prepare_fdt(const void *fw, int fw_size,
			      void **out, phys_addr_t *pa);
#endif
static void __init setup_machine_fdt(phys_addr_t dt_phys)
""")
rewrite(k/"setup.c", "\tconst char *name;\n\n\tif (dt_virt)\n\t\tmemblock_reserve(dt_phys, size);\n", """
	const char *name;
#ifdef CONFIG_SHIO_YLP_NATIVE_FDT
	const phys_addr_t firmware_dt_phys = dt_phys;
#endif

	if (dt_virt)
		memblock_reserve(dt_phys, size);

#ifdef CONFIG_SHIO_YLP_NATIVE_FDT
	/* Do not feed the incompatible stock clock/provider graph to Linux.
	 * Read the original input exactly once. New FDT resides in the
	 * permanent kernel image, so no fixmap mapping of it is required. */
	if (shio_ylp_prepare_fdt(dt_virt, size, &dt_virt, &dt_phys)) {
		pr_crit("ShioOS: live YLP board FDT contract rejected. Stop.\\n");
		while (true)
			cpu_relax();
	}
	pr_info("ShioOS: live YLP board FDT contract accepted\\n");
#endif
""")
rewrite(k/"setup.c", "\tfixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL_RO);\n", """
#ifdef CONFIG_SHIO_YLP_NATIVE_FDT
	fixmap_remap_fdt(firmware_dt_phys, &size, PAGE_KERNEL_RO);
#else
	fixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL_RO);
#endif
""")
print("Prepared opt-in YLP standard-entry candidate; no firmware tree fabricated.")
