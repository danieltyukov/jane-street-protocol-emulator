; Logic analyzer: waits for a trigger, then notes when each edge on p0, p1 and p2 happened, in 1/256 clock (65 ps). The input lines
; have steps of about 0.41 ns.
; Host word to thread 0: the pin whose edges can be the trigger in 18:16, the pins that matter in 7:0, and in 15:8 the levels they
; must have after that edge, for at least 8 clocks. 0x00101 is a rising edge of p0, 0x00909 the same while p3 is high.
; Thread 0 returns the levels of all pins 1 us after the trigger. Threads 1 to 3, for p0 to p2, each return the number of edges
; and then their times since the trigger, signed. Every edge turns its pin over, so the levels follow.
; A pin is done when it has been still for SILENCE, or after 64 edges. When all are, the host may set the next trigger.
; The timer of a pin holds four edges. They may come at any distance from 1 us before the trigger to 1 us after it. From then on
; one is stored every 16 clocks. If there were more, the thread's lost flag says so.
.clock 60MHz
.equ SILENCE 100us
.equ SIZE 64                     ; edges kept for each pin, in data memory from 64, 128 and 192 on
.equ LAG 48clk                   ; more than it takes from a trigger until all threads know about it
.data 0
go:     .word 0
start:  .word 0
.thread 0
        liw  r7, 100ms
        li   r6, 0
next:   pop  r0
        shr  r1, r0, 16
        or   r1, r1, 8
        cfg  timed, r1
        and  r3, r0, 0xff
        shr  r4, r0, 8
        and  r4, r4, r3
        sync 0
look:   edge r1, either, r7, still
        adv  1clk                ; well after the edge
        in   r2
        and  r5, r2, r3
        bne  r5, r4, look
        st   r1, [r6 + start]
        st   r7, [r6 + go]       ; anything but 0
        adv  1us - 1clk
        in   r2
        st   r6, [r6 + go]
        cfg  timed, 0
        push r2
        beq  r0, r0, next
still:  adv  r7
        beq  r0, r0, look

.thread 1
        li   r4, SIZE
        beq  r0, r0, run
.thread 2
        li   r4, 2 * SIZE
        beq  r0, r0, run
.thread 3
        li   r4, 3 * SIZE
run:    liw  r6, SILENCE
        li   r7, 0
        add  r5, r4, SIZE
arm:    shr  r1, r4, 6
        add  r1, r1, 7           ; 8 to collect edges, and the pin
        cfg  timed, r1
ready:  now  r1                  ; T stays behind the present, so the timer keeps the edges of the last LAG
        sub  r1, r1, LAG
        sett r1
        ld   r3, [r7 + go]
        beq  r3, 0, ready
        ld   r3, [r7 + start]
        sett r3
        add  r2, r4, 0
note:   edge r1, either, r6, end
        st   r1, [r2]
        add  r2, r2, 1
        bne  r2, r5, note
end:    cfg  timed, 0
        sub  r1, r2, r4
        push r1
        add  r0, r4, 0
give:   beq  r0, r2, arm
        ld   r1, [r0]
        sub  r1, r1, r3
        push r1
        add  r0, r0, 1
        beq  r0, r0, give
