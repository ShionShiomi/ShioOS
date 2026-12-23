/* SPDX-License-Identifier: GPL-2.0-only */
/* Board-specific opt-in; a legal bootloader still has to enter Linux. */
#include <linux/init.h>
#include <linux/libfdt.h>
#include <linux/memblock.h>
#include <asm/memory.h>
#include <asm/setup.h>
extern const unsigned char shio_ylp_board_begin[], shio_ylp_board_end[];
int __init shio_ylp_compose_checked(const void *fw, size_t fw_size,
				   const void *board, size_t board_size,
				   void *out, size_t capacity);
int __init shio_ylp_prepare_fdt(const void *, int, void **, phys_addr_t *);
/* Device-tree properties may point into FDT long after unflattening.
 * This is permanently kernel-owned, never free_initmem() storage. */
static unsigned char shio_ylp_tree[MAX_FDT_SIZE] __aligned(8);
int __init shio_ylp_prepare_fdt(const void *fw, int size,
			       void **out, phys_addr_t *pa)
{
	int rc;
	if (size <= 0)
		return -FDT_ERR_TRUNCATED;
	rc = shio_ylp_compose_checked(fw, size, shio_ylp_board_begin,
				     shio_ylp_board_end-shio_ylp_board_begin,
				     shio_ylp_tree, sizeof(shio_ylp_tree));
	if (rc)
		return rc;
	*pa = __pa_symbol(shio_ylp_tree);
	/* Kernel image ownership covers the whole buffer. Reserve actual
	 * tree now as well; leave the original firmware FDT reservation in place. */
	rc = memblock_reserve(*pa, fdt_totalsize(shio_ylp_tree));
	if (rc)
		return -FDT_ERR_NOSPACE;
	*out = shio_ylp_tree;
	return 0;
}
