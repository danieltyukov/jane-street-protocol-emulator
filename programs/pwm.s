; Pulse width modulation on p0 to p3, one thread each. Period and width are numbers in 1/256 clock (65 ps), so a duty cycle
; can fall between two clocks.
; The host writes data memory: at 8 the four periods and at 12 the four widths, or at 16 and 20 another such set, and then at 0
; which set counts, 8 or 16. It fills the set that is not in use and switches over with that one word. Every pin takes its new pair
; at the end of a period, so there is never a pulse of a wrong length.
; Periods from 0.9 us to 0.1 s. Width 0 is low all the time, a width as long as the period high all the time.
.clock 60MHz
.data 0
use:    .word 8
.data 8
        .word 10us, 10us, 10us, 10us, 0, 0, 0, 0
.thread 0
        li   r6, 0
        beq  r0, r0, run
.thread 1
        li   r6, 1
        beq  r0, r0, run
.thread 2
        li   r6, 2
        beq  r0, r0, run
.thread 3
        li   r6, 3
run:    cfg  data, r6
        cfg  period, 0           ; "send" is then a "pin" with its number in a setting: one bit at T, and T stays
        li   r7, 0
        li   r5, 1
        sync 64clk
next:   wait -80clk              ; look as late as possible, so that a change counts from the next period on
        ld   r0, [r7 + use]
        add  r0, r0, r6
        ld   r1, [r0]            ; period
        ld   r2, [r0 + 4]        ; width
        beq  r2, 0, low
        send r5, 1
        bgeu r2, r1, rest
        adv  r2
        sub  r1, r1, r2
low:    send r7, 1
rest:   adv  r1
        beq  r0, r0, next
