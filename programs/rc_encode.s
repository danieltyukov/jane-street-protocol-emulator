; PT2262 remote control encoder, p0 to the transmitter. A code has twelve symbols, each 0, 1 or "floating", sent as two
; pulses: short short, long long, short long.
; Host words: two bits for each symbol, first one lowest: 0 for 0, 3 for 1, 2 for floating. Each code goes out four times.
.clock 60MHz
.equ SHORT 350us
.thread 0
        liw  r4, SHORT
        liw  r5, 3 * SHORT
        sync 32clk
        pin  1, 0
next:   pop  r0
        li   r2, 4
        sync 64clk
again:  li   r3, 0
pulse:  shr  r1, r0, r3
        and  r1, r1, 1
        pin  1, 1
        bne  r1, 0, long
        adv  r4
        pin  1, 0
        adv  r5
        beq  r0, r0, more
long:   adv  r5
        pin  1, 0
        adv  r4
more:   add  r3, r3, 1
        blt  r3, 24, pulse
        pin  1, 1                         ; one more short pulse and a long silence
        adv  r4
        pin  1, 0
        adv  15 * SHORT
        adv  16 * SHORT
        sub  r2, r2, 1
        bne  r2, 0, again
        beq  r0, r0, next
