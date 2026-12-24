; SMBus controller at 100 kHz with packet error checking. p0 SCL, p1 SDA, both open drain.
; Host words: bits 7:0 data, 8 start first, 9 stop afterwards, 10 read, 11 do not acknowledge the byte read,
; 12 this byte is the packet error code: the chip fills in its own when writing.
; Every byte returns ten bits: 0 acknowledge (0: yes), 8:1 the byte on the bus, 9 the error code read was wrong.
; -1: a target held the clock for more than 25 ms.
.clock 60MHz
.equ SCL 1
.equ SDA 2
.thread 0
        cfg  timed, 8 | 0 | 1 << 4   ; time SCL, sample SDA
        cfg  period, 5us         ; SCL high, sampled in its middle
        liw  r1, top(0x07, 8)
        cfg  poly, r1            ; over every bit seen on the bus except acknowledges, whoever sent it
        cfg  crc, 0
        cfg  feed, 0
        li   r2, 0
        sync 32clk
        pin  SCL | SDA, SCL | SDA
next:   pop  r0
        sync 96clk               ; the longest way to the next pin action is 16 instructions
        and  r1, r0, 0x100
        beq  r1, 0, data
        pin  SDA, SDA            ; start, or repeated start while SCL is low
        adv  4us
        pin  SCL, SCL
high:   adv  1us                 ; SCL may be high already, so look at its level instead of waiting for an edge
        in   r1
        and  r1, r1, SCL
        beq  r1, 0, high
        sync 32clk
        adv  4.8us
        pin  SDA, 0
        adv  4.2us
        pin  SCL, 0
        adv  1us
data:   and  r1, r0, 0x400
        li   r4, 0x1fe           ; reading: let go of SDA for the byte, then acknowledge
        bne  r1, 0, reads
        and  r1, r0, 0x1000
        beq  r1, 0, write
        ld   r1, [r2 + 0x100]
        shr  r1, r1, 24
        or   r0, r0, r1          ; the host leaves the byte's place empty
write:  shl  r4, r0, 1           ; eight data bits and the acknowledge slot
        or   r4, r4, 1
        beq  r0, r0, shift
reads:  and  r1, r0, 0x800
        beq  r1, 0, shift
        or   r4, r4, 1
shift:  cfg  feed, 2
        li   r3, 9
bit:    shr  r5, r4, 7
        pin  SDA, r5             ; bit 8 of the shift register is now at SDA's place
        adv  4us
        pin  SCL, SCL
        liw  r7, 25ms
        edge r6, rise, r7, stuck ; the target may hold SCL: go on from when it really rose
        recv 1
        pin  SCL, 0              ; queued now, while the sample is still to come
        adv  1us
        get  r6
        shl  r4, r4, 1
        or   r4, r4, r6
        bne  r3, 2, more
        cfg  feed, 0             ; the ninth bit is the acknowledge
more:   sub  r3, r3, 1
        bne  r3, 0, bit
        and  r4, r4, 0x1ff
        and  r1, r0, 0x1000
        beq  r1, 0, tell
        ld   r1, [r2 + 0x100]    ; the code over a message and its own code is 0
        beq  r1, 0, tell
        or   r4, r4, 0x200
tell:   push r4
        and  r1, r0, 0x200
        beq  r1, 0, next
        cfg  crc, 0
        sync 32clk
        pin  SDA, 0              ; stop
        adv  4us
        pin  SCL, SCL
        edge r6, rise, r7, stuck
        adv  4.2us
        pin  SDA, SDA
        adv  5us
        wait 0
        beq  r0, r0, next
stuck:  li   r4, -1
        cfg  feed, 0
        cfg  crc, 0
        sync 32clk
        pin  SCL | SDA, SCL | SDA
        push r4
        beq  r0, r0, next
