.section .text.start
.globl _start
_start:
    lui sp,0x40
    call worker
    lui t0,0x80000
    sw a0,0(t0)
1:  j 1b
