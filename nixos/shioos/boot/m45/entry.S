/* SPDX-License-Identifier: MIT
 * Standard arm64 Image entry for first-light only. No EL transition,
 * bootloader writes, security changes or peripheral register access.
 */
.section .head,"ax"
.global _start
_start:
    b entry
    nop
    .quad 0
    .quad image_end - _start
    .quad 0xa
    .quad 0
    .quad 0
    .quad 0
    .word 0x644d5241
    .word 0
.section .text.entry,"ax"
entry:
    msr daifset,#15
    mrs x4,CurrentEL
    cmp x4,#4
    b.eq 1f
    cmp x4,#8
    b.ne park
    mrs x5,sctlr_el2
    b 2f
1:  mrs x5,sctlr_el1
2:  mov w6,#5
    orr w6,w6,#0x2000000
    tst w5,w6
    b.ne park
    msr spsel,#1
    adr x19, _start
    adrp x20, image_end
    add x20,x20,:lo12:image_end
    adrp x6, stack_end
    add x6,x6,:lo12:stack_end
    mov sp,x6
    mov x21,x0
    mov x1,x19
    mov x2,x20
    lsr x3,x4,#2
    bl firstlight_main
    cbz x0,park
    mov x16,x0
    mov x0,x21
    mov x1,xzr
    mov x2,xzr
    mov x3,xzr
    dsb sy
    mrs x6,sctlr_el1
    bic x6,x6,#0x1000
    msr sctlr_el1,x6
    isb
    ic iallu
    dsb sy
    isb
    br x16
park:
    wfe
    b park
.section .rodata.payload,"a"
.align 4
.global mod_start,mod_end,control_start,control_end
mod_start:
    .incbin "inputs/module.fragment"
mod_end:
.align 4
control_start:
    .incbin "inputs/control.fdt"
control_end:
.align 4
.global selection_start,selection_end
selection_start:
    .incbin "inputs/selection.bin"
selection_end:
.section .data.stack,"aw"
.align 4
    .space 16384
stack_end:
