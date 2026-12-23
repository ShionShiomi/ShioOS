/* SPDX-License-Identifier: MIT
 * Minimal independent AArch64 Linux initramfs stage marker.
 * No mounts, commands, devices opened, network, reboot, or next-stage handoff.
 */
.section .rodata
marker:
    .ascii "SHIOOS_INITRAMFS_PID1_REACHED=1\n"
marker_end:
.section .text
.global _start
.type _start, %function
_start:
    mov x8, #172                 // getpid()
    svc #0
    cmp x0, #1
    b.eq .Lpid1
    mov x0, #2                   // invoked outside PID 1: no stage marker
    mov x8, #93                  // exit(2)
    svc #0
    brk #0
.Lpid1:
    adr x19, marker
    mov x20, #(marker_end-marker)
.Lwrite:
    mov x0, #1                   // inherited stdout only
    mov x1, x19
    mov x2, x20
    mov x8, #64                  // write()
    svc #0
    cmn x0, #4                   // -EINTR: retry remaining marker
    b.eq .Lwrite
    cmp x0, #0
    b.le .Lwait                  // no exit/reboot if stdout unavailable
    cmp x0, x20
    b.hi .Lwait
    add x19, x19, x0
    sub x20, x20, x0
    cbnz x20, .Lwrite
.Lwait:
    // Indefinite zero-fd ppoll, interrupted only when Linux returns.
    // All arguments zero: no file/device access or signal mask change.
    mov x0, #0                   // fds=NULL
    mov x1, #0                   // nfds=0
    mov x2, #0                   // timeout=NULL
    mov x3, #0                   // sigmask=NULL
    mov x4, #0                   // sigsetsize=0
    mov x8, #73                  // ppoll()
    svc #0
    b .Lwait                     // never exit as PID 1
.size _start, .-_start
.section .note.GNU-stack,"",%progbits
