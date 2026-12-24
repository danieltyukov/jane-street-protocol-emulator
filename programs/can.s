; CAN 2.0A node, 500 kbit/s: thread 0 sends, thread 1 receives and acknowledges. p0 to the transceiver (or, in open
; drain, the bus itself), RX the pin that shows the bus.
; To send: a word with the identifier in 10:0 and the number of data bytes in 19:16, then two words of data, first
; byte on top. It answers 0 when somebody acknowledged, 1 when nobody did, 0x100 + n when it lost
; arbitration at the n-th bit, the start bit being the first.
; Received frames: a word like the first one, the data bytes, then 0 if the checksum was right.
.clock 60MHz
.equ RX 0
.equ ACK 0                       ; pin that acknowledges: the same as the sending one in a real node
.equ BIT 2us
.equ POLY top(0x4599, 15)
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  timed, RX << 4 | 7
        liw  r1, POLY
        cfg  poly, r1
        li   r7, 0
next:   pop  r0
        pop  r4
        pop  r5
        cfg  stuff, 16 | 5
        cfg  crc, 0
        cfg  feed, 1
        and  r1, r0, 0x7ff       ; start bit, identifier, three zeros, length: 19 bits, arbitrated one by one
        shl  r1, r1, 20
        shr  r2, r0, 16
        shl  r3, r2, 13
        or   r1, r1, r3
        li   r3, 0
        sync 64clk
arb:    shr  r6, r1, 31
        both r6, 1
        shl  r1, r1, 1
        add  r3, r3, 1
        get  r0
        bne  r0, r6, lost
        blt  r3, 19, arb
data:   beq  r2, 0, check
        shr  r3, r4, 24
        sendm r3, 8
        shl  r4, r4, 8
        shr  r3, r5, 24
        or   r4, r4, r3
        shl  r5, r5, 8
        sub  r2, r2, 1
        beq  r0, r0, data
check:  ld   r1, [r7 + 0x100]
        shr  r1, r1, 17
        cfg  feed, 0
        sendm r1, 15
        cfg  stuff, 0
        li   r1, -1
        bothm r1, 2              ; delimiter and acknowledge slot
        send r1, 11              ; delimiter, end of frame, pause
        get  r2
        and  r2, r2, 1
        push r2
        beq  r0, r0, next
lost:   add  r3, r3, 0x100
        push r3
        adv  300us               ; let the winner finish
        beq  r0, r0, next

.thread 1
        cfg  period, BIT
        cfg  timed, RX << 4 | 8 | RX
        cfg  follow, 3           ; every edge moves the sampling point by a quarter of its error
        liw  r1, POLY
        cfg  poly, r1
        li   r7, 0
        liw  r6, 100ms
        sync 0
idle:   cfg  stuff, 16 | 5
        cfg  crc, 0
        cfg  feed, 2
        edge r1, fall, r6, quiet
        recvm 19
        get  r0
        and  r2, r0, 15
        shr  r1, r0, 7
        and  r1, r1, 0x7ff
        shl  r3, r2, 16
        or   r1, r1, r3
        push r1
bytes:  beq  r2, 0, sum
        recvm 8
        get  r1
        push r1
        sub  r2, r2, 1
        beq  r0, r0, bytes
sum:    recvm 15
        get  r1
        ld   r1, [r7 + 0x100]    ; the checksum over itself leaves nothing
        cfg  feed, 0
        recv 1                   ; the delimiter, behind a stuffed bit if the checksum ended in five equal ones
        get  r3
        bne  r1, 0, bad
        pin  1 << ACK, 0         ; acknowledge
        adv  BIT
        pin  1 << ACK, 1 << ACK
        push r1
bad:    beq  r1, 0, over
        push r1
over:   adv  8 * BIT             ; the end of the frame has no falling edge
        sync 0
        beq  r0, r0, idle
quiet:  sync 0
        beq  r0, r0, idle
