/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Memory of the chip m0sim pretends to be. */
ENTRY(_start)
SECTIONS
{
    .text 0 : { *(.text*) *(.rodata*) }
    .data : { *(.data*) }
    ASSERT(SIZEOF(.data) == 0, "m0sim does not set up initial data")
    .bss 0x20000000 (NOLOAD) : { *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.ARM.*) *(.comment*) *(.stack_sizes*) }
}
