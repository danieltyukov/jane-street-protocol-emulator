; IRIG-B time code generator (IRIG standard 200-04, signal B004): 100 pulses per second as levels without a carrier, in a frame
; for every second with time, day, year, control bits and seconds of the day. A 0 is high for 2 ms, a 1 for 5 ms, a marker for 8 ms.
; PPS is a pulse every second from a clock or a GPS receiver. Each frame begins 2 us after its rising edge. If an edge is missing,
; the frame begins on the chip's own time, SLACK later.
; The host sends ten words with the first second to send, one for each tenth of the frame, as the bits between two markers,
; the first bit lowest: seconds, minutes, hours, days (each units + tens << 5), hundreds of days, year (units + tens << 5),
; control bits, control bits, seconds of the day modulo 512, seconds of the day / 512.
; The next edge of PPS starts the first frame, and from there on the chip counts by itself, leap years included.
; The words stay in data memory 0 to 9. There the host may change them, away from the end of a second.
.clock 60MHz
.equ BIT 10ms
.equ SLACK BIT / 100             ; how far an edge of PPS may be from where the chip expects it
.equ LATE 2us                    ; from the edge to the frame
.equ OUT 0                       ; pin numbers
.equ PPS 1
.data 10                         ; where the first six words start again, in the same form
        .word 6 << 5, 6 << 5, 2 << 5 | 4, 10 << 5, 10, 10 << 5
.thread 0
        cfg  timed, 8 | PPS
        sync 32clk
        pin  1 << OUT, 0
        li   r4, 0
fill:   pop  r0
        st   r0, [r4 + 0]
        add  r4, r4, 1
        bne  r4, 10, fill
        sync 0
        li   r1, 500us
first:  edge r0, rise, r1, later
hit:    li   r7, LATE            ; from the start of the second to the start of the frame
        adv  r7
frame:  li   r4, 0
tenth:  ld   r5, [r4 + 0]
        li   r6, 1 << 9          ; every tenth pulse is a marker
        bne  r4, 0, ten
        shl  r5, r5, 1
        or   r6, r6, 1           ; and so is the first one
ten:    li   r3, 10
pulse:  gett r2
        pin  1 << OUT, 1 << OUT
        adv  BIT * 2 / 10
        and  r1, r5, 1
        beq  r1, 0, zero
        adv  BIT * 3 / 10
zero:   and  r1, r6, 1
        beq  r1, 0, fall
        adv  BIT * 6 / 10
fall:   pin  1 << OUT, 0
        liw  r1, BIT
        add  r2, r2, r1
        sett r2
        shr  r5, r5, 1
        shr  r6, r6, 1
        sub  r3, r3, 1
        bne  r3, 0, pulse
        add  r4, r4, 1
        bne  r4, 10, tenth
        li   r4, 0               ; one second on
count:  ld   r0, [r4 + 0]
        add  r0, r0, 1
        and  r1, r0, 15
        bne  r1, 10, units
        add  r0, r0, (1 << 5) - 10
units:  ld   r1, [r4 + 10]
        beq  r0, r1, carry
        st   r0, [r4 + 0]
        beq  r0, r0, day
carry:  li   r0, 0
        st   r0, [r4 + 0]
        beq  r4, 5, day          ; nothing counts the centuries
        add  r4, r4, 1
        beq  r0, r0, count
day:    li   r1, 0
        li   r3, 0
        bge  r4, 3, midnight
        ld   r3, [r1 + 8]        ; seconds of the day
        add  r3, r3, 1
        shr  r2, r3, 9
        beq  r2, 0, low
        ld   r3, [r1 + 9]
        add  r3, r3, 1
midnight: st r3, [r1 + 9]
        li   r3, 0
low:    st   r3, [r1 + 8]
        blt  r4, 3, second
        ld   r0, [r1 + 5]        ; is the year a multiple of 4
        shr  r2, r0, 4
        add  r0, r0, r2
        and  r0, r0, 3
        li   r2, 3 << 9 | 6 << 5 | 6
        bne  r0, 0, common
        add  r2, r2, 1
common: ld   r0, [r1 + 4]
        shl  r0, r0, 9
        ld   r3, [r1 + 3]
        or   r0, r0, r3
        bne  r0, r2, second      ; is this the day after the last one
        st   r1, [r1 + 4]
        li   r0, 1
        st   r0, [r1 + 3]
        li   r4, 5
        beq  r0, r0, count
second: gett r0                  ; look for the edge of PPS around the end of this second
        sub  r0, r0, r7
        li   r1, SLACK
        sub  r0, r0, r1
        sett r0
        add  r1, r1, r1
        edge r0, rise, r1, miss
        beq  r0, r0, hit
miss:   li   r7, SLACK + LATE
        adv  r1
        adv  LATE
        beq  r0, r0, frame
later:  adv  r1
        beq  r0, r0, first
