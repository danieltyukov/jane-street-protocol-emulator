; VAN bus (ISO 11519-3) at 125 kbit/s, the sender of a frame. p0 to the transceiver, or in open drain the bus itself; RX is the
; pin that shows the bus. 0 is dominant.
; Host words: identifier in 15:4, the four command bits (EXT, RAK, R/W, RTR) in 3:0, number of data bytes in 20:16 (up to 28),
; then the data, four bytes in a word and the first on top. The chip waits until the bus has been at rest for 18 slots, and adds
; the checksum.
; The answer is 0 if somebody acknowledged, 1 if nobody did, 2 if another node with a lower identifier took the bus.
; Of every four bits the last is followed by its opposite, so four bits take five slots of 8 us. Two zeros in that place end the data.
.clock 60MHz
.equ SLOT 8us
.equ RX 0
.thread 0
        cfg  period, SLOT
        cfg  data, 0
        liw  r1, top(0x0f9d, 15)
        cfg  poly, r1
        liw  r7, 18 * SLOT       ; acknowledge (2), end of frame (8) and pause (8): nobody may begin before
        sync 32clk
        pin  1, 1
next:   cfg  timed, RX << 4 | RX
        pop  r0
        shr  r2, r0, 16
        add  r2, r2, 3
        shr  r2, r2, 2
        li   r1, 0
fill:   beq  r1, r2, listen
        pop  r3
        st   r3, [r1 + 0]
        add  r1, r1, 1
        beq  r0, r0, fill
listen: cfg  timed, RX << 4 | 8 | RX
        sync 0
busy:   edge r3, either, r7, free
        beq  r0, r0, busy
free:   adv  r7
        sync 96clk
        li   r1, 0b0000          ; start of frame
        jal  r6, group
        li   r1, 0b1110
        jal  r6, group
        liw  r1, top(0x7fff, 15)
        cfg  crc, r1
        li   r5, 12
head:   shr  r1, r0, r5
        jal  r6, group
        sub  r5, r5, 4
        bge  r5, 0, head
        shr  r0, r0, 16
        shl  r0, r0, 1
        li   r5, 0
data:   beq  r5, r0, check
        shr  r1, r5, 3
        ld   r1, [r1 + 0]
        shl  r2, r5, 2
        shl  r1, r1, r2
        shr  r1, r1, 28
        jal  r6, group
        add  r5, r5, 1
        beq  r0, r0, data
check:  li   r5, 0
        ld   r5, [r5 + 0x100]
        xor  r5, r5, -1
        li   r0, 3
sum:    shr  r1, r5, 28
        jal  r6, group
        shl  r5, r5, 4
        sub  r0, r0, 1
        bne  r0, 0, sum
        shr  r1, r5, 29          ; the last three bits and the end of the data
        shl  r1, r1, 2
        jal  r6, slots
        li   r1, 3               ; let go for two slots. Who has the frame pulls the bus down in the second
        both r1, 2
        get  r1
        shr  r1, r1, 1
        push r1
        beq  r0, r0, next
clash:  pin  1, 1
        li   r1, 2
        push r1
        beq  r0, r0, next

group:  and  r1, r1, 15          ; four bits and the opposite of the last
        shl  r2, r1, 1
        xor  r1, r1, 1
        and  r1, r1, 1
        or   r1, r1, r2
slots:  cfg  feed, 1             ; five slots, each compared with what the bus makes of it
        li   r3, 4
slot:   bne  r3, 0, go
        cfg  feed, 0             ; the fifth is not part of the checksum
go:     shr  r2, r1, r3
        and  r2, r2, 1
        both r2, 1
        get  r4
        bne  r4, r2, clash
        sub  r3, r3, 1
        bge  r3, 0, slot
        jr   r6
