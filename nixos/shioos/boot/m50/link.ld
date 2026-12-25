ENTRY(_start)
SECTIONS {
  . = 0;
  .head : { KEEP(*(.head)) }
  .gate : { KEEP(*(.gate)) }
  . = 0x100;
  .selection : { KEEP(*(.selection)) }
  . = 0x1000;
  .module : { KEEP(*(.module)) }
  . = 0x100000;
  .control : { KEEP(*(.control)) }
  . = 0x1c0000;
  .fallback : { *(.fallback.entry) *(.text*) *(.rodata*) *(.data*) }
  . = 0x1f0000;
  .stack : { *(.stack) }
  .bss : { *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) *(.gnu*) }
  ASSERT(SIZEOF(.head) == 64, "wrong ARM64 header")
  ASSERT(ADDR(.gate) + SIZEOF(.gate) <= 0x100, "gate overlaps selection")
  ASSERT(SIZEOF(.selection) == 188, "wrong selection size")
  ASSERT(ADDR(.module) + SIZEOF(.module) < 0x100000, "module overflow")
  ASSERT(ADDR(.control) + SIZEOF(.control) < 0x120000, "control overflow")
  ASSERT(ADDR(.fallback) + SIZEOF(.fallback) <= 0x1f0000, "fallback overflow")
  ASSERT(ADDR(.stack) + SIZEOF(.stack) == 0x200000, "wrong stack extent")
  ASSERT(SIZEOF(.bss) == 0, "uninitialized linked storage not accepted")
}
