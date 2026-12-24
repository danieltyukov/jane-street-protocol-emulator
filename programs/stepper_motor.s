; Step and direction for a stepper motor driver, with a ramp. p0 step, p1 direction.
; Host words: the number of steps, negative for backwards, then the microseconds between two steps at full speed. The
; motor starts and stops at half speed and changes by an eighth of the time with every step.
.clock 60MHz
.thread 0
        sync 32clk
        pin  3, 0
        liw  r7, 2us
next:   pop  r0
        pop  r1
        shl  r2, r1, 14                   ; microseconds times 15360, the units in one
        shl  r1, r1, 10
        sub  r1, r2, r1
        shr  r4, r1, 3
        sub  r1, r1, r7
        li   r3, 2
        bge  r0, 0, go
        li   r3, 0
        xor  r0, r0, -1
        add  r0, r0, 1
go:     sync 64clk
        pin  2, r3
        adv  5us
        li   r2, 0
step:   pin  1, 1
        adv  r7
        pin  1, 0
        adv  r1
        sub  r0, r0, 1                    ; steps to go
        add  r2, r2, 1                    ; steps done
        add  r5, r2, 0
        blt  r5, r0, ramp
        add  r5, r0, 0
ramp:   bge  r5, 8, fast                  ; the nearer end decides how slow
        adv  r4
        add  r5, r5, 1
        beq  r0, r0, ramp
fast:   bne  r0, 0, step
        beq  r0, r0, next
