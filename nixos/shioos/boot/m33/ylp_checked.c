/* SPDX-License-Identifier: GPL-2.0-only */
/* Shared by the host preflight and kernel entry. Never infer a board ID or
 * memory geometry from a static image. All platform checks are upstream. */
#ifdef __KERNEL__
#include <linux/init.h>
#include <linux/libfdt.h>
#include <linux/string.h>
#else
#include <stdint.h>
#include <string.h>
#include <libfdt.h>
#define __init
#endif
#include "ylp_compose.h"
int __init shio_ylp_compose_checked(const void *, size_t, const void *, size_t,
				   void *, size_t);
int __init shio_ylp_compose_checked(const void *fw, size_t fw_size,
				   const void *board, size_t board_size,
				   void *out, size_t capacity)
{
	int rc;
	if (!fw || !board || !out || fw_size < FDT_V17_SIZE ||
	    board_size < FDT_V17_SIZE || capacity < FDT_V17_SIZE ||
	    fw_size > 2U*1024*1024 || board_size > 2U*1024*1024 ||
	    capacity > 2U*1024*1024)
		return -FDT_ERR_TRUNCATED;
	rc = fdt_check_full(fw, fw_size);
	if (rc)
		return rc;
	rc = fdt_check_full(board, board_size);
	if (rc)
		return rc;
	rc = ylp_compose(fw, board, out, capacity);
	if (rc)
		return rc;
	return fdt_check_full(out, capacity);
}
