; TLC5620, four 8-bit digital to analog converters. p0 data, p1 clock, p2 LOAD, p3 LDAC, 1 MHz.
; Host words: value in 7:0, bit 8 for twice the range, converter in 10:9. Bit 11 lets all outputs take their new values.
.clock 60MHz
.thread 0
        cfg  period, 1us
        cfg  data, 0
        cfg  clock, 8 | 1 | 32            ; it samples at the falling edge
        sync 32clk
        pin  15, 12
next:   pop  r0
        sync 64clk
        sendm r0, 11
        adv  250ns
        pin  4, 0
        adv  250ns
        pin  4, 4
        adv  250ns
        and  r1, r0, 0x800
        beq  r1, 0, next
        pin  8, 0
        adv  250ns
        pin  8, 8
        adv  250ns
        beq  r0, r0, next
