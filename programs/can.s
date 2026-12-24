; CAN 2.0A node, 500 kbit/s: thread 0 sends, thread 1 receives and acknowledges. p0 to the transceiver (or, in open
; drain, the bus itself), RX the pin that shows the bus.
; To send: a word with the identifier in 10:0 and the number of data bytes in 19:16, then two words of data, first
; byte on top. It answers 0 when somebody acknowledged, 1 when nobody did, 0x100 + n when it lost
; arbitration at the n-th bit, the start bit being the first.
; Received frames, its own among them, come as the same three words after the acknowledge. Bit 11 is set for a remote request,
; bit 31 if the checksum was wrong. If the host is slow to take them, the next frame is not acknowledged and its sender repeats it.
; It starts 11 bits after the last edge on the bus, together with others that waited. Error frames are not sent.
.clock 60MHz
.equ RX 0
.equ ACK 0                       ; pin that acknowledges: the same as the sending one in a real node
.equ BIT 2us
.equ POLY top(0x4599, 15)
.data 0
sending: .word 0                 ; not 0 from the start bit on, unless the arbitration is lost: nobody acknowledges himself
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  timed, RX << 4 | 7
        liw  r1, POLY
        cfg  poly, r1
        li   r7, 0
next:   st   r7, [r7 + sending]
        pop  r0
        pop  r4
        pop  r5
        cfg  stuff, 16 | 5
        cfg  crc, 0
        cfg  feed, 1
        and  r1, r0, 0x7ff       ; start bit, identifier, three zeros, length: 19 bits
        shl  r1, r1, 20
        shr  r2, r0, 16
        shl  r3, r2, 13
        or   r1, r1, r3
        liw  r3, 11 * BIT - 64clk
        cfg  timed, RX << 4 | 8 | RX
        sync 0
busy:   edge r6, either, r3, free
        beq  r0, r0, busy
free:   cfg  timed, RX << 4 | 7
        li   r3, 1
        st   r3, [r7 + sending]
        li   r3, 0
        adv  11 * BIT
arb:    shr  r6, r1, 31
        both r6, 1
        shl  r1, r1, 1
        add  r3, r3, 1
        get  r0
        bne  r0, r6, lost
        blt  r3, 13, arb         ; two nodes can differ up to here, one bit at a time
        shr  r3, r1, 26
        sendm r3, 6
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
lost:   st   r7, [r7 + sending]
        add  r3, r3, 0x100
        push r3
        beq  r0, r0, next

.thread 1
        cfg  period, BIT
        cfg  follow, 3           ; every edge moves the sampling point by a quarter of its error
        liw  r1, POLY
        cfg  poly, r1
        liw  r6, 10 * BIT
wait:   cfg  timed, RX << 4 | 8 | RX
        cfg  stuff, 16 | 5
        cfg  crc, 0
        cfg  feed, 2
        li   r4, 0
        li   r5, 0
        sync 0
inside: edge r1, either, r6, idle
        beq  r0, r0, inside      ; somebody else's frame, of which the start was missed
idle:   adv  r6
        edge r1, fall, r6, idle
        recvm 19
        get  r0
        and  r2, r0, 15
        blt  r2, 9, size
        li   r2, 8               ; the length codes above 8 mean 8 as well
size:   and  r1, r0, 0x40
        beq  r1, 0, head
        li   r2, 0               ; a remote request has a length, but no data
head:   shl  r7, r2, 16
bytes:  beq  r2, 0, sum
        recvm 8
        shr  r3, r5, 24          ; r4 and r5 are one long shift register
        shl  r4, r4, 8
        or   r4, r4, r3
        shl  r5, r5, 8
        sub  r2, r2, 1
        get  r1
        or   r5, r5, r1
        beq  r0, r0, bytes
sum:    recvm 15
        shr  r3, r7, 16
fill:   beq  r3, 8, full         ; the first byte goes to the top
        shr  r1, r5, 24
        shl  r4, r4, 8
        or   r4, r4, r1
        shl  r5, r5, 8
        add  r3, r3, 1
        beq  r0, r0, fill
full:   shr  r1, r0, 7
        and  r1, r1, 0x7ff
        or   r7, r7, r1
        and  r1, r0, 0x40
        shl  r1, r1, 5
        or   r7, r7, r1
        get  r1
        ld   r1, [r2 + 0x100]    ; r2 is 0; the checksum over itself leaves nothing
        ld   r3, [r2 + sending]
        cfg  feed, 0
        recv 1                   ; the delimiter, behind a stuffed bit if the checksum ended in five equal ones
        get  r0
        bne  r1, 0, bad
        bne  r3, 0, give
        pin  1 << ACK, 0         ; acknowledge
        adv  BIT
        pin  1 << ACK, 1 << ACK
        beq  r0, r0, give
bad:    li   r1, 1
        shl  r1, r1, 31
        or   r7, r7, r1
give:   cfg  timed, RX << 4 | RX ; no edges are collected while the host takes its time
        push r7
        push r4
        push r5
        beq  r0, r0, wait
