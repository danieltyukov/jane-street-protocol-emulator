; JTAG host, 600 kHz. p0 TDI, p1 TCK, p2 TDO, p3 TMS. Each host word is 16 clocks: TDI in bits 15:0 and TMS in 31:16,
; lowest bit first. It returns the 16 bits of TDO.
.clock 60MHz
.thread 0
        cfg  period, baud(600000)
        cfg  data, 0
        cfg  clock, 8 | 1
        cfg  timed, 2 << 4 | 7
        sync 32clk
        pin  11, 9
next:   pop  r0
        sync 64clk
        li   r2, 16
        li   r3, 0
bit:    shr  r1, r0, 13          ; TMS to the place of p3
        pin  8, r1
        both r0, 1
        shr  r0, r0, 1
        get  r1
        shl  r1, r1, 16
        or   r3, r3, r1
        shr  r3, r3, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        push r3
        beq  r0, r0, next
