; AC '97, the link between a PC and its sound chip: the PC side. p0 SYNC, p1 data out, p2 data in, p3 bit clock, p4 RESET#.
; The sound chip makes the clock, 12.288 MHz, less than five clocks of this chip. Of the 256 bits in a frame only the first 56
; are used here, to reach the registers. In the rest the program looks where the clock is by now and corrects the next frame.
; Host words: register in 22:16, data in 15:0, bit 23 to read. It answers a read with register in 22:16 and data in 15:0, and
; anything with ffffffff when there is no clock.
.clock 60MHz
.equ BIT baud(12288000)
.data 0
request: .word 0
begin:   .word 0
heard:   .word 0
.thread 0
        cfg  period, BIT
        cfg  data, 1
        cfg  timed, 2 << 4 | 8 | 3
        li   r7, 0
        liw  r6, 10ms
        sync 32clk
        pin  19, 0
        adv  2us
        pin  16, 16
        edge r0, rise, r6, dead
        cfg  timed, 2 << 4 | 3
        adv  200 * BIT
        jal  r5, measure
frame:  gett r1                           ; T is the rising clock edge at which SYNC rises
        st   r1, [r7 + begin]
        signal 2
        li   r3, 0x4000                   ; the first 15 bits of slot 0: only "ready"
        li   r4, 0
        ld   r2, [r7 + request]
        beq  r2, 0, out
        st   r7, [r7 + request]
        shr  r4, r2, 16                   ; slot 1: read or write, register
        shl  r4, r4, 24
        shr  r4, r4, 12
        li   r3, 0x6000                   ; slot 1 is valid
        shl  r1, r2, 8
        shl  r2, r2, 16                   ; slot 2: the data
        shr  r2, r2, 12
        bge  r1, 0, write
        li   r2, 0
        beq  r0, r0, out
write:  li   r3, 0x7000                   ; and so is slot 2
out:    pin  1, 1
        adv  BIT
        sendm r3, 15
        pin  1, 0
        sendm r7, 1
        sendm r4, 20
        bothm r2, 20
        get  r1
        ld   r0, [r7 + heard]             ; slots 0 and 1 from the other side
        shl  r2, r0, 1
        bge  r2, 0, quiet                 ; slot 1 valid?
        shl  r2, r0, 2
        bge  r2, 0, quiet                 ; slot 2 valid?
        shl  r2, r0, 17
        shr  r2, r2, 25
        shl  r2, r2, 16
        shr  r1, r1, 4
        or   r1, r1, r2
        push r1
quiet:  adv  60 * BIT                     ; to clock edge 117 of the frame
        jal  r5, measure
        beq  r0, r0, frame
measure: wait -12clk                       ; look at the clock for a moment: T becomes the true time of that edge
        cfg  timed, 2 << 4 | 8 | 3
        edge r0, rise, r6, dead
        cfg  timed, 2 << 4 | 3
        adv  139 * BIT
        jr   r5
dead:   li   r0, -1
        push r0
        halt
.thread 1
        cfg  period, BIT
        cfg  timed, 2 << 4
        li   r7, 0
again:  await
        ld   r1, [r7 + begin]
        sett r1
        adv  BIT
        recvm 32
        get  r0
        st   r0, [r7 + heard]
        beq  r0, r0, again
.thread 2
        li   r7, 0
        liw  r6, 0x80000000               ; marks a request, since writing 0 to register 0 is one too
more:   pop  r0
        or   r0, r0, r6
busy:   ld   r1, [r7 + request]
        bne  r1, 0, busy
        st   r0, [r7 + request]
        beq  r0, r0, more
