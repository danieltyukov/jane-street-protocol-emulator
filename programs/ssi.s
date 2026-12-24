; SSI master for one absolute encoder with Gray code. p0 is the clock, p1 the encoder's data line.
; Any host word asks for a position. The answer is the position in binary, with the bit that follows it on the line on top:
; the encoder's error bit, or 0 if it has none. Without an encoder that bit is 1 as well, because the line rests high.
; Every rising edge of the clock brings a bit, the highest first. It is read when the next pulse begins, so it has half a
; period for its way through the cable.
.clock 60MHz
.equ BIT baud(400000)
.equ BITS 25                     ; of the position, up to 31
.equ PAUSE 30us                  ; the longest monoflop time: only then the encoder takes a new position
.equ CLOCK 0                     ; pin numbers
.equ DATA 1
.thread 0
        cfg  data, CLOCK
        cfg  code, 2             ; one bit of ones is one clock pulse: low, then high
        cfg  period, BIT
        cfg  timed, DATA << 4
        li   r7, -1
        sync 0
        adv  PAUSE
next:   pop  r0
        sync 200clk
        gett r1
        adv  BIT / 4             ; this line code is read at 3/4 of a bit, and a quarter later the next pulse begins
        recvm BITS + 1
        sett r1
        send r7, BITS + 1
        adv  PAUSE
        get  r0
        shl  r1, r0, 31
        shr  r0, r0, 1
        li   r2, 16
gray:   shr  r3, r0, r2          ; every bit is the sum of all above it
        xor  r0, r0, r3
        shr  r2, r2, 1
        bne  r2, 0, gray
        or   r0, r0, r1
        push r0
        beq  r0, r0, next
