/* SPDX-License-Identifier: GPL-2.0-only */
	.section .init.rodata,"a"
	.balign 8
	.global shio_ylp_board_begin, shio_ylp_board_end
shio_ylp_board_begin:
	.incbin "arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb"
shio_ylp_board_end:
	.previous
