; SENT sensor (SAE J2716) with ticks of 3 us, on p0. It sends one frame after the other and takes what to say from word 0 of
; data memory, which the host may change at any time: the status nibble in 27:24, then six data nibbles, the first one on
; top. The chip adds the checksum over the data. Before the first word arrives it sends zeros.
; A nibble n is 12 + n ticks from one fall to the next, the pulse that begins a frame 56. The wire is low for 5 of them.
.clock 60MHz
.equ TICK 3us
.equ FRAME 0                     ; ticks in a frame, 284 or more: a pause pulse fills it up. 0: no pause pulse
.data 0
frame:  .word 0
steps:  .word 0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5     ; the checksum after four more zeros
.thread 0
        li   r7, 0
        sync 64clk
next:   ld   r0, [r7 + frame]
        li   r1, 5               ; the checksum starts with this
        li   r4, FRAME - 56 - 8 * 12 - 12
        li   r2, 56 - 12
        jal  r5, pulse
        li   r3, 24
nibble: shr  r2, r0, r3
        and  r2, r2, 15
        beq  r3, 24, tell        ; the status is not part of the checksum
        ld   r1, [r1 + steps]
        xor  r1, r1, r2
tell:   sub  r4, r4, r2
        jal  r5, pulse
        sub  r3, r3, 4
        bge  r3, 0, nibble
        ld   r2, [r1 + steps]
        sub  r4, r4, r2
        jal  r5, pulse
        blt  r4, 0, next
        add  r2, r4, 0
        jal  r5, pulse
        beq  r0, r0, next

pulse:  pin  1, 0                ; 12 ticks and r2 more
        adv  5 * TICK
        pin  1, 1
        adv  7 * TICK
more:   beq  r2, 0, sent
        adv  TICK
        sub  r2, r2, 1
        beq  r0, r0, more
sent:   jr   r5
