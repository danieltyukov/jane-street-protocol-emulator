; I2C controller at up to 400 kHz with clock stretching. p0 SCL, p1 SDA, both open drain.
; Host words: bits 7:0 data, 8 start first, 9 stop afterwards, 10 read, 11 do not acknowledge the byte read.
; Every byte returns nine bits: the byte on the bus, then the acknowledge bit (0 is an acknowledge).
.clock 60MHz
.equ SCL 1
.equ SDA 2
.thread 0
        cfg  timed, 8 | 0 | 1 << 4   ; time SCL, sample SDA
        cfg  period, 1.2us       ; SCL high, sampled in its middle
        liw  r7, 10ms            ; longest clock stretch accepted
        sync 32clk
        pin  SCL | SDA, SCL | SDA
next:   pop  r0
        sync 64clk               ; the longest way to the next pin action is ten instructions
        and  r1, r0, 0x100
        beq  r1, 0, data
        pin  SDA, SDA            ; start, or repeated start while SCL is low
        adv  0.9us
        pin  SCL, SCL
high:   adv  0.7us               ; SCL may be high already, so look at its level instead of waiting for an edge
        in   r1
        and  r1, r1, SCL
        beq  r1, 0, high
        sync 32clk
        adv  0.2us
        pin  SDA, 0
        adv  0.7us
        pin  SCL, 0
        adv  0.8us
data:   shl  r4, r0, 1           ; eight data bits and the acknowledge slot
        or   r4, r4, 1
        and  r1, r0, 0x400
        beq  r1, 0, shift
        li   r4, 0x1fe           ; reading: let go of SDA for the byte, then acknowledge
        and  r1, r0, 0x800
        beq  r1, 0, shift
        or   r4, r4, 1
shift:  li   r3, 9
bit:    shr  r5, r4, 7
        pin  SDA, r5             ; bit 8 of the shift register is now at SDA's place
        adv  0.5us
        pin  SCL, SCL
        edge r6, rise, r7, stuck ; the target may hold SCL: go on from when it really rose
        recv 1
        pin  SCL, 0              ; queued now, while the sample is still to come
        adv  0.8us
        get  r6
        shl  r4, r4, 1
        or   r4, r4, r6
        sub  r3, r3, 1
        bne  r3, 0, bit
        and  r4, r4, 0x1ff
        push r4
        and  r1, r0, 0x200
        beq  r1, 0, next
        pin  SDA, 0              ; stop
        adv  0.9us
        pin  SCL, SCL
        edge r6, rise, r7, stuck
        adv  0.7us
        pin  SDA, SDA
        adv  1.3us
        wait 0
        beq  r0, r0, next
stuck:  li   r4, -1
        push r4
        beq  r0, r0, next
