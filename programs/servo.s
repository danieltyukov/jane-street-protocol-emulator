; Four model servos on p0 to p3, one thread each, 50 pulses a second.
; Host words to a thread: its pulse in microseconds in bits 15:0, usually 1000 to 2000, and how many pulses in 31:16.
.clock 60MHz
.thread 0
        sync 32clk
        pin  15, 0
        li   r6, 0
        beq  r0, r0, run
.thread 1
        li   r6, 1
        beq  r0, r0, run
.thread 2
        li   r6, 2
        beq  r0, r0, run
.thread 3
        li   r6, 3
run:    cfg  data, r6                     ; the same code for all: only the pin differs
        liw  r5, 5ms
        li   r0, 3                        ; high, high, low, each for half a pulse
next:   pop  r1
        shr  r3, r1, 16
        and  r1, r1, 0xffff
        shl  r2, r1, 13                   ; half of it, in units: microseconds times 7680
        shl  r1, r1, 9
        sub  r2, r2, r1
        cfg  period, r2
        shl  r4, r5, 2                    ; the rest of 20 ms
        sub  r4, r4, r2
        sub  r4, r4, r2
        sub  r4, r4, r2
        sync 64clk
again:  send r0, 3
        adv  r4
        sub  r3, r3, 1
        bne  r3, 0, again
        beq  r0, r0, next
