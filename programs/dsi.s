; DSI lighting control, the predecessor of DALI, on p0. Host words: the brightness for all lamps on the line, 0 to 255.
.clock 60MHz
.equ HALF baud(1200)
.thread 0
        liw  r1, HALF                     ; a whole bit at 600 bit/s is longer than the longest period
        cfg  period, r1
        cfg  data, 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        shl  r0, r0, 23                   ; the start bit is a 0
        li   r2, 9
        sync 64clk
bit:    shr  r1, r0, 31
        li   r3, 0b10                     ; a 0 is high and then low, a 1 the other way round
        sub  r3, r3, r1
        sendm r3, 2
        shl  r0, r0, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        pin  1, 1
        adv  4 * HALF                     ; stop bits and a pause
        adv  8 * HALF
        beq  r0, r0, next
