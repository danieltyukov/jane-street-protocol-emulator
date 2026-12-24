; CAN FD (ISO 11898-1) at 500 kbit/s, and 2 Mbit/s from the bit rate switch to the end of the checksum: the sender of a frame.
; p0 to the transceiver, or in open drain the bus itself; RX is the pin that shows the bus. 0 is dominant.
; Host words: identifier in 10:0 and the length code in 19:16, then the data, four bytes in a word and the first on top.
; The answer is 0 if somebody acknowledged, 1 if nobody did, 2 if another node with a lower identifier took the bus.
; The program first writes the frame with its stuffed bits into memory, because CAN FD counts them and has them in the checksum.
; Then it waits until the bus has been at rest for 11 bits.
.clock 60MHz
.equ RX 0
.equ BIT 2us
.equ FAST 500ns
.equ LATE (BIT - FAST) / 5       ; the rate changes at the sampling point, 80 % into a bit: so much of a slow bit is left
.equ DATA 16                     ; in data memory: the bits from the error state bit on, 32 in a word
.equ HEAD 48                     ; the bits before those, how many they are, and how many there are in DATA
.equ HEADS 49
.equ DATAS 50
.equ GROUPS 51                   ; fours of bits in the checksum, before the last bit
.data 0
        .word 0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64     ; bytes for each length code
.thread 0
        cfg  data, 0
        sync 32clk
        pin  1, 1
next:   cfg  timed, RX << 4 | RX
        pop  r7
        and  r0, r7, 0x7ff       ; start bit, identifier, then 0, 0, FD format, 0, bit rate switch: 17 bits
        shl  r0, r0, 5
        add  r0, r0, 0b00101
        shl  r0, r0, 15
        li   r1, 17
        li   r2, 1
        li   r3, 0
        li   r5, 0
        jal  r6, put
        li   r4, 0
        st   r2, [r4 + HEAD]
        st   r3, [r4 + HEADS]
        li   r3, 0
        shr  r7, r7, 16
        liw  r0, top(0x1685b, 17)
        li   r1, 4
        blt  r7, 11, short
        liw  r0, top(0x102899, 21)      ; more than 16 bytes
        li   r1, 5
short:  cfg  poly, r0
        st   r1, [r4 + GROUPS]
        shl  r0, r7, 27          ; error state 0, length code
        li   r1, 5
        jal  r6, put
        ld   r7, [r7 + 0]
        shl  r7, r7, 3
fill:   beq  r7, 0, ready
        pop  r0
        li   r1, 32
        bge  r7, r1, whole
        add  r1, r7, 0
whole:  sub  r7, r7, r1
        jal  r6, put
        beq  r0, r0, fill
ready:  li   r7, 0
        st   r3, [r7 + DATAS]
        and  r4, r3, 31
        li   r1, 32
        sub  r1, r1, r4
        shl  r1, r2, r1
        shr  r4, r3, 5
        st   r1, [r4 + DATA]
        xor  r6, r2, 1           ; the first fixed bit: the opposite of the last one
        and  r5, r5, 7           ; the number of stuffed bits modulo 8, in Gray code, and its parity
        shr  r4, r5, 1
        xor  r4, r4, r5
        shl  r4, r4, 1
        and  r5, r5, 1
        or   r5, r5, r4

        cfg  period, BIT
        li   r1, 1
        shl  r1, r1, 31
        cfg  crc, r1
        cfg  feed, 1
        ld   r2, [r7 + HEAD]
        ld   r3, [r7 + HEADS]
        cfg  timed, RX << 4 | 8 | RX
        liw  r1, 11 * BIT
        sync 0
busy:   edge r0, either, r1, free
        beq  r0, r0, busy
free:   adv  r1
        sync 32clk
arb:    sub  r3, r3, 1           ; bit by bit up to the switch
        beq  r3, 0, switch
        shr  r4, r2, r3
        and  r4, r4, 1
        both r4, 1
        get  r0
        beq  r0, r4, arb
        pin  1, 1
        li   r1, 2
        push r1
        beq  r0, r0, next
switch: li   r1, 1
        send r1, 1
        gett r0
        sub  r0, r0, LATE
        sett r0
        cfg  period, FAST
        ld   r3, [r7 + DATAS]
        li   r1, 0
        shr  r2, r3, 5
words:  beq  r1, r2, last
        ld   r0, [r1 + DATA]
        sendm r0, 32
        add  r1, r1, 1
        beq  r0, r0, words
last:   ld   r0, [r1 + DATA]
        and  r3, r3, 31
bits:   beq  r3, 0, check
        shr  r4, r0, 31
        send r4, 1
        shl  r0, r0, 1
        sub  r3, r3, 1
        beq  r0, r0, bits
check:  cfg  feed, 0             ; the fixed bits are not in the checksum, the number of stuffed bits is
        send r6, 1
        cfg  feed, 1
        sendm r5, 4
        cfg  feed, 0
        xor  r5, r5, 1
        send r5, 1
        ld   r2, [r7 + 0x100]
        ld   r3, [r7 + GROUPS]
group:  shr  r0, r2, 28
        sendm r0, 4
        xor  r0, r0, 1
        send r0, 1
        shl  r2, r2, 4
        sub  r3, r3, 1
        bne  r3, 0, group
        shr  r2, r2, 31
        send r2, 1
        li   r1, 1
        send r1, 1               ; delimiter, the end of it at the slow rate
        adv  LATE
        adv  BIT * 4 / 5
        in   r1                  ; who has the frame pulls the bus down
        shr  r1, r1, RX
        and  r1, r1, 1
        push r1
        beq  r0, r0, next

put:    and  r4, r2, 31          ; appends the r1 upper bits of r0 to r2 and stuffs. r3 counts all of them, r5 the stuffed
        beq  r4, 0, stuff
        beq  r4, 31, stuff
        shr  r4, r0, 31
        shl  r0, r0, 1
        sub  r1, r1, 1
        beq  r0, r0, one
stuff:  add  r5, r5, 1
        xor  r4, r4, 1
        and  r4, r4, 1
one:    shl  r2, r2, 1
        or   r2, r2, r4
        add  r3, r3, 1
        and  r4, r3, 31
        bne  r4, 0, room
        shr  r4, r3, 5
        st   r2, [r4 + DATA - 1]
room:   bne  r1, 0, put
        jr   r6
