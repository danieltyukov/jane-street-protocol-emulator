; I2S transmitter, 16-bit stereo. p0 data, p1 bit clock, p2 word select. Host words: left 31:16, right 15:0.
; At 48 kHz a bit is 39.0625 clocks long; the bit clock is exact on average and every edge is within a step of its place.
.clock 60MHz
.equ RATE 48000
.thread 0
        cfg  period, baud(RATE * 32)
        cfg  data, 0
        cfg  clock, 8 | 1
        pop  r0
        sync 64clk
        pin  7, 0
        li   r1, 0
next:   sendm r1, 1              ; the last bit of the word before comes after word select has changed
        shr  r1, r0, 17
        sendm r1, 15
        pin  4, 4
        shr  r1, r0, 16
        sendm r1, 1
        shr  r1, r0, 1
        sendm r1, 15
        pin  4, 0
        and  r1, r0, 1
        pop  r0
        beq  r0, r0, next
