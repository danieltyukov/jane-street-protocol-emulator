; One digit of a seven-segment display, common cathode. Segments a to g on p0 to p6, the decimal point on p7.
; Host words: the digit, 0 to 15. Bit 4 lights the point.
.clock 60MHz
.data 0
font:   .byte 0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f, 0x77, 0x7c, 0x39, 0x5e, 0x79, 0x71
.thread 0
        sync 32clk
        pin  255, 0
next:   pop  r0
        shr  r1, r0, 2
        and  r1, r1, 3
        ld   r1, [r1 + font]
        and  r2, r0, 3
        shl  r2, r2, 3
        shr  r1, r1, r2
        and  r1, r1, 0x7f
        and  r2, r0, 16
        shl  r2, r2, 3
        or   r1, r1, r2
        sync 64clk
        pin  255, r1
        adv  1ms
        beq  r0, r0, next
