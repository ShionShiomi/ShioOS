ENTRY(_start)
SECTIONS {
  . = 0;
  .head : { KEEP(*(.head)) }
  .text : { *(.text.entry) *(.text*) }
  .rodata : { *(.rodata*) }
  .data : { *(.data*) }
  . = ALIGN(4096) - 1;
  .image_end : { BYTE(0); }
  image_end = .;
  /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) *(.gnu*) }
  ASSERT(SIZEOF(.head) == 64, "wrong ARM64 header")
}
