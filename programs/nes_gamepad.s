; Nintendo game controller, seen from the console: p0 latch in, p1 clock in, p2 data out. Host words: the buttons, a 1
; for each one that is held, A in bit 7, then B, select, start, up, down, left, right. The last word stays valid.
; Thread 0 takes new words, so that the answer to the console never waits for the host.
.clock 60MHz
.thread 1
        cfg  timed, 8 | 1
        li   r7, 100us
        li   r6, 0
        sync 32clk
        pin  4, 4
idle:   sync 0
        in   r1
        and  r1, r1, 1
        beq  r1, 0, idle
        ld   r0, [r6 + 0]
        xor  r0, r0, -1
        shl  r0, r0, 24
        li   r3, 8
        sync 40clk
bit:    shr  r1, r0, 31
        shl  r1, r1, 2
        pin  4, r1               ; the console reads before each rise of the clock
        edge r2, rise, r7, idle
        adv  1us
        shl  r0, r0, 1
        sub  r3, r3, 1
        bne  r3, 0, bit
        pin  4, 0
        beq  r0, r0, idle
.thread 0
        li   r1, 0
word:   pop  r0
        st   r0, [r1 + 0]
        beq  r0, r0, word
