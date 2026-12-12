ENTRY(_start)
SECTIONS {
 . = 0;
 .text : { *(.text.start) *(.text .text.*) }
 .rodata : { *(.rodata .rodata.*) }
 .data : { *(.sdata .sdata.* .data .data.*) }
 .bss : { *(.sbss .sbss.* .bss .bss.*) }
}
