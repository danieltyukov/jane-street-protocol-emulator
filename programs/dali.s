; DALI lighting control, forward frames, on p0. Host words: address byte in bits 15:8, command in 7:0.
.clock 60MHz
.thread 0
        liw  r1, baud(1200)
        cfg  period, r1
        cfg  data, 0
        cfg  code, 2             ; Manchester, a 1 is a rise in the middle
        sync 32clk
        pin  1, 1
next:   pop  r0
        li   r1, 1
        shl  r1, r1, 16
        or   r0, r0, r1          ; start bit
        sync 32clk
        sendm r0, 17
        pin  1, 1
        adv  12 * baud(2400)     ; two stop bits and the pause before the next frame
        adv  12 * baud(2400)
        beq  r0, r0, next
