; DSHOT, the digital throttle of a motor controller (ESC), on p0. Plain: push-pull, idle low, no answer. BIDIRECTIONAL: open
; drain with a pull-up, everything upside down, and the ESC answers each frame on the same wire.
; Host words: the throttle (48 to 2047) or a command in bits 11:1, and bit 0 asks for telemetry on the ESC's other wire.
; The chip adds the checksum. When BIDIRECTIONAL it returns the 12 bits of the answer, usually the length of an electrical
; turn: bits 8:0, shifted left by bits 11:9, in us. 0x1000: the answer was damaged. 0x2000: there was none.
.clock 60MHz
.equ RATE 600000                 ; or 300000, 150000
.equ BIDIRECTIONAL 0
.equ BIT baud(RATE)
.equ ONE 0.75 * BIT              ; length of the pulse, and of the shorter one for a 0
.equ ZERO 0.375 * BIT
.equ OFF BIDIRECTIONAL
.equ ON 1 - BIDIRECTIONAL
.data 0
; The answer's five-bit groups and what they stand for. 16: not in use
group:  .word 16, 16, 16, 16, 16, 16, 16, 16, 16,  9, 10, 11, 16, 13, 14, 15
        .word 16, 16,  2,  3, 16,  5,  6,  7, 16,  0,  8,  1, 16,  4, 12, 16
.thread 0
        cfg  period, baud(RATE * 5 / 4)  ; the answer is a little faster
        cfg  code, 1
        cfg  follow, 2
        li   r5, BIT
        sync 32clk
        pin  1, OFF
next:   pop  r0
        shr  r1, r0, 4           ; checksum: the three groups of four bits, XOR
        shr  r2, r0, 8
        xor  r1, r1, r2
        xor  r1, r1, r0
        xor  r1, r1, 15 * BIDIRECTIONAL
        and  r1, r1, 15
        shl  r0, r0, 4
        or   r0, r0, r1
        shl  r0, r0, 16
        li   r4, 16
        cfg  timed, 0
        sync 64clk
bit:    li   r1, ZERO
        bge  r0, 0, pulse
        li   r1, ONE
pulse:  pin  1, ON
        adv  r1
        pin  1, OFF
        sub  r1, r5, r1
        adv  r1
        shl  r0, r0, 1
        sub  r4, r4, 1
        bne  r4, 0, bit
        li   r1, BIDIRECTIONAL
        beq  r1, 0, pause

        wait 0
        cfg  timed, 8
        cfg  stuff, 0            ; the wire starts from 1
        li   r3, 0x2000
        li   r1, 60us            ; the ESC begins after about 30 us
        edge r2, fall, r1, tell
        recvm 21                 ; each bit is 0 where the level changes. The first one is the start
        get  r0
        xor  r0, r0, -1
        shl  r0, r0, 12
        li   r4, 4
        li   r3, 0
        li   r2, 0               ; the checksum: the four groups together leave 0
five:   shr  r1, r0, 27
        ld   r1, [r1 + group]
        bge  r1, 16, bad
        shl  r3, r3, 4
        or   r3, r3, r1
        xor  r2, r2, r1
        shl  r0, r0, 5
        sub  r4, r4, 1
        bne  r4, 0, five
        shr  r3, r3, 4
        beq  r2, 0, tell
bad:    li   r3, 0x1000
tell:   push r3
pause:  adv  2 * BIT
        beq  r0, r0, next
