; S/PDIF digital audio on p0. Host words: one stereo sample, left in the high half, right in the low half.
; A bit is two half cells and the level changes at the start of each bit, and in the middle of a 1. `send` with the
; line code "change on a 0" does the rest: a 0 becomes 01, a 1 becomes 00, and the preambles are words like any other.
; Two threads take turns, thread 0 for the left channel and thread 1 for the right: while one sends, the other
; prepares. Each half has an even number of changes, so both always start from the same level.
.clock 60MHz
.equ RATE 48000
.equ HALF 64 * baud(128 * RATE)
.equ SAMPLE 16                   ; data memory: the sample and the start of its frame, for thread 1
.equ START 17
.thread 0
        cfg  period, baud(128 * RATE)
        cfg  data, 0
        cfg  code, 1
        li   r1, 0               ; table in data memory: four bits to eight half cells
fill:   and  r2, r1, 1
        shl  r2, r2, 1
        and  r3, r1, 2
        shl  r3, r3, 2
        or   r2, r2, r3
        and  r3, r1, 4
        shl  r3, r3, 3
        or   r2, r2, r3
        and  r3, r1, 8
        shl  r3, r3, 4
        or   r2, r2, r3
        xor  r2, r2, 0xaa
        st   r2, [r1 + 0]
        add  r1, r1, 1
        blt  r1, 16, fill
        li   r7, 0
block:  li   r6, 192             ; frames in a block, the first of which has a preamble of its own
        li   r3, 0xc6
frame:  pop  r0
        sync 400clk              ; when the host was too slow: enough of a lead for the work on one half
        gett r1
        st   r0, [r7 + SAMPLE]
        st   r1, [r7 + START]
        signal 2
        shr  r1, r0, 16
        jal  r5, half
        adv  HALF
        li   r3, 0x36
        sub  r6, r6, 1
        bne  r6, 0, frame
        beq  r0, r0, block

.thread 1
        cfg  period, baud(128 * RATE)
        cfg  data, 0
        cfg  code, 1
        li   r7, 0
right:  await
        ld   r1, [r7 + START]
        sett r1
        adv  HALF
        ld   r1, [r7 + SAMPLE]
        shl  r1, r1, 16
        shr  r1, r1, 16
        li   r3, 0x96
        jal  r5, half
        beq  r0, r0, right

; one half: the preamble in r3, the sample in the low half of r1
half:   shr  r4, r1, 8           ; parity
        xor  r4, r4, r1
        shr  r2, r4, 4
        xor  r4, r4, r2
        shr  r2, r4, 2
        xor  r4, r4, r2
        shr  r2, r4, 1
        xor  r4, r4, r2
        and  r4, r4, 1
        shl  r4, r4, 27
        shl  r1, r1, 8           ; below the 16 bits are eight unused ones, above them validity, user and status bit
        or   r1, r1, r4
        li   r2, 8
low:    and  r4, r1, 15
        ld   r4, [r4 + 0]
        shl  r4, r4, r2
        or   r3, r3, r4
        shr  r1, r1, 4
        add  r2, r2, 8
        blt  r2, 32, low
        li   r0, 0
        li   r2, 0
high:   and  r4, r1, 15
        ld   r4, [r4 + 0]
        shl  r4, r4, r2
        or   r0, r0, r4
        shr  r1, r1, 4
        add  r2, r2, 8
        blt  r2, 32, high
        send r3, 32
        send r0, 32
        jr   r5
