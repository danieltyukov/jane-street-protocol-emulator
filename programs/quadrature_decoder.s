; Reads a knob or motor with an incremental encoder: p0 is its A, p1 its B. Every edge counts, up when A leads and down when B does.
; For each host word, whatever it is, thread 0 returns two: the count, and the time from one edge of A to the next, which is
; two steps, in 1/256 clock (65 ps). It is negative when the count goes down. If A has been still for longer than that, the longer time
; is returned: the speed is that or less. 0 is a standstill of STILL, or a direction that has only just changed.
; At most 1.2 million steps a second.
.clock 60MHz
.equ A 0
.equ B 1
.equ STILL 100ms
.equ COUNT 0                     ; data memory, for A and for B: edges counted by it,
.equ LAST 1                      ; when the last one was,
.equ STEP 2                      ; and how long after the one before
.data 0
a:      .word 0, 0, 0
b:      .word 0, 0, 0
.thread 0
        li   r7, 0
next:   pop  r0
        ld   r1, [r7 + a + COUNT]
        ld   r2, [r7 + b + COUNT]
        add  r1, r1, r2
        push r1
        ld   r1, [r7 + a + STEP]
        ld   r2, [r7 + a + LAST]
        beq  r1, 0, tell
        now  r3
        sub  r3, r3, r2
        sub  r3, r3, 100clk      ; an edge needs some time until it is counted
        blt  r1, 0, down
        bge  r1, r3, tell
        add  r1, r3, 0
        beq  r0, r0, tell
down:   sub  r3, r7, r3
        blt  r1, r3, tell
        add  r1, r3, 0
tell:   push r1
        beq  r0, r0, next

.thread 1
        li   r6, a
        li   r1, 8 | A
        li   r5, 0
        beq  r0, r0, run
.thread 2
        li   r6, b
        li   r1, 8 | B
        li   r5, 1
run:    cfg  timed, r1
        liw  r7, STILL
        li   r4, 0
        li   r0, 0               ; the direction before: 1, -1 or not known
        sync 0
turn:   edge r1, either, r7, still
        adv  1clk                ; well after the edge
        in   r2
        shr  r3, r2, B
        shr  r2, r2, A
        xor  r2, r2, r3          ; A and B differ after an edge of A when A leads, and are the same after one of B
        xor  r2, r2, r5
        and  r2, r2, 1
        sub  r3, r2, 1           ; 0 up, -1 down
        or   r2, r3, 1           ; 1 up, -1 down
        add  r4, r4, r2
        st   r4, [r6 + COUNT]
        ld   r4, [r6 + LAST]
        st   r1, [r6 + LAST]
        sub  r1, r1, r4
        xor  r1, r1, r3
        sub  r1, r1, r3
        beq  r0, r2, same
        li   r1, 0
same:   st   r1, [r6 + STEP]
        add  r0, r2, 0
        ld   r4, [r6 + COUNT]
        beq  r0, r0, turn
still:  adv  r7
        li   r0, 0
        st   r0, [r6 + STEP]
        beq  r0, r0, turn
