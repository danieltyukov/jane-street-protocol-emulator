; BiSS C master for one position encoder. p0 is the clock MA, p1 the encoder's data line SLO.
; Any host word asks for a position. The answer is two words: the position, then the encoder's error bit in bit 1 and its warning
; bit in bit 0 as it sent them (1: nothing wrong), with 4 on top if the checksum does not fit. -1 alone: no encoder answered.
; All bits are timed from the edge with which the start bit arrives, so the cable may be as long as it likes. The delay
; measured before it, from the second clock pulse to its answer, tells how many pulses the encoder still needs.
.clock 60MHz
.equ RATE 2000000
.equ BIT baud(RATE)
.equ BITS 26                     ; of the position, up to 32
.equ MA 0                        ; pin numbers
.equ SLO 1
.equ CHECKED top(0x02, 6)        ; what an inverted checksum leaves behind
.data 0
begin:  .word 0                  ; first edge of the clock
end:    .word 0                  ; no pulse begins after this
.thread 0
        cfg  timed, SLO << 4 | 8 | SLO
        cfg  period, BIT
        liw  r1, top(0x03, 6)
        cfg  poly, r1
        cfg  feed, 2
        li   r7, 0
        liw  r6, 40us            ; the longest line delay, processing time and timeout there is
        sync 0
        adv  r6                  ; the encoder may be in the middle of something
next:   pop  r0
        sync 200clk
        cfg  crc, 0
        gett r1
        st   r1, [r7 + begin]
        add  r2, r1, r6
        add  r2, r2, r6
        st   r2, [r7 + end]
        signal 2
        adv  3 * BIT / 2         ; the second rising edge of the clock
        gett r1
        edge r2, fall, r6, silent
        sub  r1, r2, r1          ; the line delay
        edge r2, rise, r6, silent
        sub  r2, r2, r1
        liw  r1, (2 + BITS + 2 + 6) * BIT
        add  r2, r2, r1
        st   r2, [r7 + end]
        adv  BIT
        recv 1                   ; always 0
        recvm BITS
        get  r1
        recvm 2
        get  r2
        recvm 6
        get  r3
        ld   r3, [r7 + 0x100]
        liw  r4, CHECKED
        beq  r3, r4, tell
        or   r2, r2, 4
tell:   push r1
        push r2
        edge r1, rise, r6, next  ; ready for more
        beq  r0, r0, next
silent: li   r1, -1
        push r1
        ld   r1, [r7 + end]
        sett r1
        adv  r6
        beq  r0, r0, next

.thread 1
        cfg  data, MA
        cfg  code, 2             ; one bit of ones is one clock pulse: low, then high
        cfg  period, BIT
        li   r7, 0
        li   r0, 1
idle:   await
        ld   r1, [r7 + begin]
        sett r1
pulse:  send r0, 1
        gett r1
        ld   r2, [r7 + end]
        sub  r1, r1, r2
        blt  r1, 0, pulse
        beq  r0, r0, idle
