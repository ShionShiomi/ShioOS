/* SPDX-License-Identifier: MIT
 * Raw ARM64 Image, compatible with the normal ABL handoff.
 * Direct fixed-base path preserves x0-x3 and original U-Boot guards.
 * Fallback copies only validated disjoint RAM ranges; no storage writes.
 */
.section .head,"ax"
.global _start
_start:
    b gate
    nop
    .quad 0
    .quad 0x200000
    .quad 0xa
    .quad 0
    .quad 0
    .quad 0
    .word 0x644d5241
    .word 0
.section .gate,"ax"
gate:
    mrs x4, CurrentEL
    cmp x4,#4
    b.ne park
    msr daifset,#15
    mrs x5,sctlr_el1
    mov w6,#0x1005
    orr w6,w6,#0x2000000
    tst w5,w6
    b.ne park
    orr x7,x1,x2
    orr x7,x7,x3
    cbnz x7,park
    msr spsel,#1
    adr x9,_start
    mov x10,#0xc7800000
    cmp x9,x10
    b.eq mod_start
    /* Only enter relocated path on nonintersecting 2 MiB intervals. */
    adds x11,x9,#0x200,lsl #12
    b.cs park
    add x12,x10,#0x200,lsl #12
    cmp x11,x10
    b.ls 1f
    cmp x9,x12
    b.lo park
1:  b fallback_entry
park:
    wfe
    b park
.section .selection,"a"
.global selection_start,selection_end
selection_start:
    .incbin "inputs/selection.bin"
selection_end:
.section .module,"ax"
.global mod_start,mod_end
mod_start:
    .incbin "inputs/module.fragment"
mod_end:
.section .control,"a"
.global control_start,control_end
control_start:
    .incbin "inputs/control.fdt"
control_end:
.section .fallback.entry,"ax"
fallback_entry:
    /* Use only the private source-image stack. FDT remains live. */
    adrp x6,stack_end
    add x6,x6,:lo12:stack_end
    mov sp,x6
    mov x21,x0
    adrp x1,_start
    add x1,x1,:lo12:_start
    add x2,x1,#0x200,lsl #12
    mov x3,#1
    bl firstlight_main
    cbnz x0,2f
    b park
2:  mov x16,x0
    mov x0,x21
    mov x1,xzr
    mov x2,xzr
    mov x3,xzr
    dsb sy
    ic iallu
    dsb sy
    isb
    br x16
.section .stack,"aw"
    .space 0x10000
stack_end:
