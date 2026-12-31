/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Free flash behind the stock code, free RAM above it (FLASHING-PLAN.md, 4). */
MEMORY {
    flash (rx) : ORIGIN = 0x00019400, LENGTH = 0x22C00      /* up to 0x3C000: from there on the pages of settings.c */
    low (rwx) : ORIGIN = 0x20002790, LENGTH = 0x80        /* unused heap of the stock firmware, see hook.c */
    ram (rwx) : ORIGIN = 0x20002E00, LENGTH = 0x1200      /* up to 0x20004000, so 16 KB of RAM are enough */
}
ENTRY(f98_hook)
PHDRS { code PT_LOAD; data PT_LOAD; vars PT_LOAD; low PT_LOAD; }
SECTIONS {
    .text : { KEEP(*(.hook)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); } > flash :code
    .data : { data_start = .; *(.data .data.*) . = ALIGN(4); data_end = .; } > ram AT > flash :data
    data_load = LOADADDR(.data);
    .mark (NOLOAD) : { KEEP(*(.mark)) } > ram :vars
    .bss (NOLOAD) : { bss_start = .; *(.bss .bss.*) *(COMMON) . = ALIGN(4); bss_end = .; } > ram :vars
    /* At the top, so that running over damages our own data first. */
    .stack (NOLOAD) : { . = ALIGN(8); stack_bottom = .; . += STACK_SIZE; stack_top = .; } > ram :vars
    .low (NOLOAD) : { *(.low) } > low :low
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) }
}
