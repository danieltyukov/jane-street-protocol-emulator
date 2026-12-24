; ST7735 colour display, 10 MHz. p0 data, p1 clock, p2 data or command, p3 chip select.
; Host words: a byte in 7:0. Bit 8: it is data, not a command. Bit 9: last byte of the transfer.
.clock 60MHz
.thread 0
        cfg  period, 100ns
        cfg  data, 0
        cfg  clock, 8 | 1
        sync 40clk
        pin  15, 8
next:   pop  r0
        sync 40clk
        pin  8, 0
byte:   shr  r1, r0, 6
        and  r1, r1, 4
        adv  20ns
        pin  4, r1
        adv  20ns
        sendm r0, 8
        and  r1, r0, 0x200
        bne  r1, 0, stop
        pop  r0
        sync 40clk
        beq  r0, r0, byte
stop:   sync 40clk
        pin  8, 8
        adv  100ns
        beq  r0, r0, next
