; A node on a Luos network (Robus: one open-drain wire at 1 Mbaud) on p0. Thread 0 sends, thread 1 receives.
; To thread 0: the number of bytes in the message (a header of 7, then the data), then the bytes, four in a word and the first
; one lowest. The chip waits until the bus has been quiet for 20 bits, adds the CRC and returns 0, or 1 after a collision,
; or 2 if an acknowledge was asked for and none came.
; From thread 1: every message for this node, or for everybody, or for a kind or a topic: the number of bytes, then each byte.
; Messages for SERVICE or NODE are acknowledged by the chip when their sender asks for it.
.clock 60MHz
.equ BIT 1us
.equ SERVICE 2                   ; the 12-bit numbers under which this node can be reached
.equ NODE 1
.equ QUIET 20us
.equ TALKING 0xff                ; word in data memory: this node is sending
.equ RX 64                       ; where the message being received is kept, a byte in a word
.thread 0
        cfg  data, 0
        cfg  period, BIT
        sync 32clk
        pin  1, 1
next:   pop  r1
        li   r2, 0
        shl  r4, r1, 0
        add  r4, r4, 3
        shr  r4, r4, 2
fill:   pop  r0
        st   r0, [r2 + 0]
        add  r2, r2, 1
        bne  r2, r4, fill
        liw  r7, 0xffff
        liw  r6, QUIET
        cfg  timed, 8            ; look at the wire only while there is something to send
        sync 0
quiet:  edge r4, either, r6, free
        beq  r0, r0, quiet
free:   adv  r6
        sync 96clk
        li   r2, 0
        li   r4, 1
        st   r4, [r2 + TALKING]
send:   shr  r4, r2, 2
        ld   r0, [r4 + 0]
        shl  r4, r2, 3
        shr  r0, r0, r4
        jal  r5, byte
        add  r2, r2, 1
        bne  r2, r1, send
        add  r3, r7, 0           ; the CRC, its low byte first
        add  r0, r3, 0
        jal  r5, byte
        shr  r0, r3, 8
        jal  r5, byte
        li   r2, 0
        li   r7, 0
        ld   r0, [r2 + 0]
        shr  r0, r0, 16
        and  r0, r0, 15
        beq  r0, 1, asked        ; to a service, with acknowledge
        bne  r0, 6, over         ; to a node, with acknowledge
asked:  li   r7, 2
        edge r4, fall, r6, over
        adv  BIT
        recv 8
        get  r0
        adv  BIT
        bne  r0, 0x0f, over
        li   r7, 0
over:   wait 0
        cfg  timed, 0
        li   r2, 0
        st   r2, [r2 + TALKING]
        push r7
        beq  r0, r0, next
clash:  li   r7, 1
        beq  r0, r0, over

byte:   and  r0, r0, 0xff        ; sends the lowest byte of r0 and takes it into the CRC in r7
        shl  r4, r0, 1
        or   r4, r4, 0x200
        bge  r2, 4, alone
        both r4, 10              ; the first four bytes are compared with what the wire makes of them
        adv  BIT
alone:  blt  r2, 4, sum
        send r4, 10
sum:    shr  r4, r7, 8
        xor  r4, r4, r0
        shl  r7, r7, 8
        xor  r7, r7, r4          ; polynomial x^16 + x^2 + x + 1, a byte at a time
        shl  r4, r4, 1
        xor  r7, r7, r4
        shl  r4, r4, 1
        xor  r7, r7, r4
        and  r7, r7, 0xffff
        bge  r2, 4, sent
        get  r4
        shr  r4, r4, 1
        and  r4, r4, 0xff
        bne  r4, r0, clash
sent:   jr   r5

.thread 1
        cfg  timed, 8
        cfg  data, 0
        cfg  period, BIT
        liw  r7, 15us
        sync 0
rest:   edge r6, either, r7, gap ; whatever is left of this message is not for us
        beq  r0, r0, rest
gap:    adv  r7
        li   r3, 0
        li   r4, 300
        liw  r2, 0xffff
take:   edge r6, fall, r7, gap
        adv  BIT
        recv 8
        get  r0
        bge  r3, r4, crc
        st   r0, [r3 + RX]
        shr  r6, r2, 8
        xor  r6, r6, r0
        shl  r2, r2, 8
        xor  r2, r2, r6
        shl  r6, r6, 1
        xor  r2, r2, r6
        shl  r6, r6, 1
        xor  r2, r2, r6
        and  r2, r2, 0xffff
        add  r3, r3, 1
        bne  r3, 7, take
        ld   r4, [r3 + RX - 2]   ; the length of the data
        ld   r6, [r3 + RX - 1]
        shl  r6, r6, 8
        or   r4, r4, r6
        add  r4, r4, 7
        blt  r4, 136, take
        beq  r0, r0, rest        ; too long to be a message
crc:    beq  r3, r4, first
        shl  r0, r0, 8
        xor  r2, r2, r0
        jal  r1, meant
        beq  r2, 0, good
        beq  r5, 0, rest
        li   r0, 0x23e           ; asked for an acknowledge: say that the CRC was wrong
        jal  r1, reply
        beq  r0, r0, rest
first:  xor  r2, r2, r0
        add  r3, r3, 1
        beq  r0, r0, take
good:   beq  r5, 0, give
        li   r0, 0x21e           ; 0x0f between a start and a stop bit
        jal  r1, reply
give:   push r4
        li   r3, 0
each:   ld   r0, [r3 + RX]
        push r0
        add  r3, r3, 1
        bne  r3, r4, each
        beq  r0, r0, rest

reply:  adv  2us                 ; from the start of the stop bit
        sync 32clk
        send r0, 10
        jr   r1

meant:  li   r3, 0               ; returns if the message is for this node, with r5 = 1 to acknowledge it
        ld   r6, [r3 + TALKING]
        bne  r6, 0, rest
        li   r5, 0
        ld   r3, [r3 + RX + 2]
        and  r3, r3, 15          ; 0 service, 1 with acknowledge, 2 kind, 3 everybody, 4 topic, 5 node, 6 with acknowledge
        beq  r3, 2, yes
        beq  r3, 3, yes
        beq  r3, 4, yes
        li   r6, SERVICE
        blt  r3, 5, whose
        li   r6, NODE
whose:  add  r5, r3, 0
        li   r3, 0
        ld   r0, [r3 + RX]
        ld   r3, [r3 + RX + 1]
        shl  r3, r3, 4
        shr  r0, r0, 4
        or   r3, r3, r0
        bne  r3, r6, rest
        beq  r5, 1, yes
        shr  r5, r5, 1           ; 0 and 5 want no acknowledge, 6 does
        and  r5, r5, 1
yes:    jr   r1
