; A turning knob: two signals a quarter period apart on p0 and p1.
; Host words: steps to turn in bits 15:0, signed, and microseconds for each step in 31:16.
.clock 60MHz
.thread 0
        sync 32clk
        pin  3, 0
        li   r5, 0
next:   pop  r0
        shr  r1, r0, 16
        shl  r2, r1, 14                   ; the time of a step: microseconds times 15360
        shl  r3, r1, 10
        sub  r2, r2, r3
        shl  r0, r0, 16
        sar  r0, r0, 16
        li   r4, 1
        bge  r0, 0, turn
        li   r4, -1
turn:   sync 32clk
step:   beq  r0, 0, next
        add  r5, r5, r4
        and  r1, r5, 3                    ; Gray code of the position
        shr  r3, r1, 1
        xor  r3, r3, r1
        adv  r2
        pin  3, r3
        sub  r0, r0, r4
        beq  r0, r0, step
