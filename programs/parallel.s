; Parallel output with a strobe, seven bits at 1.5 MHz: p0 to p6 data, p7 rises when they are valid.
; Host words: four values, the first in the low byte.
.clock 60MHz
.equ HALF baud(3000000)
.thread 0
        sync 32clk
        pin  255, 0
next:   pop  r0
        sync 64clk
        li   r2, 4
item:   and  r1, r0, 0x7f
        pin  255, r1
        adv  HALF
        pin  128, 128
        adv  HALF
        shr  r0, r0, 8
        sub  r2, r2, 1
        bne  r2, 0, item
        pin  128, 0
        beq  r0, r0, next
