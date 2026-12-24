; USB Power Delivery message on the CC line. p0 the line, p1 high while p0 drives it (p0 in mode "tri").
; Host words: the 16-bit header, then as many 32-bit data objects as its bits 14:12 say. The program adds preamble,
; start and end of packet, the 4b5b code and the CRC-32.
.clock 60MHz
.equ LEFT 16                     ; data memory: objects still to come
.thread 0
        cfg  period, baud(600000)          ; two half cells to a bit
        cfg  data, 0
        cfg  code, 1             ; a 0 changes the level: "01" is a data 0, "00" a data 1
        li   r2, 0               ; 4b5b table to data memory, from words that hold six codes each
        liw  r1, 30 | 9 << 5 | 20 << 10 | 21 << 15 | 10 << 20 | 11 << 25
        jal  r7, codes
        liw  r1, 14 | 15 << 5 | 18 << 10 | 19 << 15 | 22 << 20 | 23 << 25
        jal  r7, codes
        liw  r1, 26 | 27 << 5 | 28 << 10 | 29 << 15
        jal  r7, codes
next:   pop  r0
        shr  r1, r0, 12
        and  r1, r1, 7
        li   r7, 0
        st   r1, [r7 + LEFT]
        li   r3, -1              ; CRC
        sync 64clk
        pin  2, 2
        liw  r1, 0x22222222      ; preamble: 64 bits 0101...
        send r1, 32
        send r1, 32
        send r1, 32
        send r1, 32
        li   r1, 0x18            ; start of packet: sync-1 three times, sync-2
        jal  r7, symbol
        li   r1, 0x18
        jal  r7, symbol
        li   r1, 0x18
        jal  r7, symbol
        li   r1, 0x11
        jal  r7, symbol
        li   r5, 4
        jal  r6, nibbles
object: li   r7, 0
        ld   r1, [r7 + LEFT]
        beq  r1, 0, crc
        sub  r1, r1, 1
        st   r1, [r7 + LEFT]
        pop  r0
        li   r5, 8
        jal  r6, nibbles
        beq  r0, r0, object
crc:    xor  r0, r3, -1
        li   r5, 8
        jal  r6, nibbles
        li   r1, 0x0d            ; end of packet
        jal  r7, symbol
        li   r1, 2               ; one more change ends the last bit
        send r1, 2
        pin  1, 0
        adv  2us
        pin  2, 0
        adv  25us                ; gap between messages
        beq  r0, r0, next

; r5 nibbles of r0, lowest first, through the CRC and the code table
nibbles:
        and  r1, r0, 15
        xor  r3, r3, r1
        li   r2, 4
shift:  and  r4, r3, 1
        shr  r3, r3, 1
        beq  r4, 0, even
        liw  r4, 0xedb88320
        xor  r3, r3, r4
even:   sub  r2, r2, 1
        bne  r2, 0, shift
        ld   r1, [r1 + 0]
        jal  r7, symbol
        shr  r0, r0, 4
        sub  r5, r5, 1
        bne  r5, 0, nibbles
        jr   r6
symbol: li   r2, 5               ; five bits of r1, lowest first
bit:    and  r4, r1, 1
        xor  r4, r4, 1
        shl  r4, r4, 1
        send r4, 2
        shr  r1, r1, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        jr   r7
codes:  and  r3, r1, 31
        st   r3, [r2 + 0]
        add  r2, r2, 1
        shr  r1, r1, 5
        bne  r1, 0, codes
        jr   r7
