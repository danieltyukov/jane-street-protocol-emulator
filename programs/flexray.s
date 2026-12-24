; FlexRay static frame at 10 Mbit/s on p0, channel A. Host words: indicators and frame number in 31:16, payload length
; in 16-bit words in 14:8, cycle in 5:0; then the payload, highest byte first, two 16-bit words to a host word.
; The frame is put together in data memory first, with both checksums: every word there holds three bytes, each with
; its byte start (1, 0) in front. That leaves one `send` to 3 us of frame.
.clock 60MHz
.equ LEFT 255                    ; data memory: payload bytes still to come
.thread 0
        cfg  period, 100ns
        cfg  data, 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        shr  r5, r0, 8
        and  r5, r5, 0x7f
        shr  r1, r0, 16          ; the 20 bits under the header checksum: two indicators, number, length
        shl  r1, r1, 19
        shl  r2, r5, 12
        or   r1, r1, r2
        li   r2, 20
        li   r4, 0x1a
sum:    shl  r3, r4, 21
        xor  r3, r3, r1
        shl  r4, r4, 1
        bge  r3, 0, zero
        xor  r4, r4, 0x385
zero:   shl  r1, r1, 1
        sub  r2, r2, 1
        bne  r2, 0, sum
        and  r2, r4, 0x7ff
        shr  r1, r0, 16          ; first four bytes
        shl  r1, r1, 16
        shl  r3, r5, 9
        or   r1, r1, r3
        shr  r3, r2, 2
        or   r1, r1, r3
        shl  r2, r2, 6           ; the fifth
        and  r0, r0, 0x3f
        or   r0, r0, r2
        li   r6, 0
        st   r0, [r6 + 0]
        shl  r5, r5, 1
        li   r0, LEFT
        st   r5, [r0 + 0]
        liw  r3, top(0xfedcba, 24)
        li   r4, 1
        li   r2, 4
        ld   r5, [r6 + 0]
        st   r5, [r6 + 254]
        jal  r7, bytes
        li   r1, 254
        ld   r1, [r1 + 0]
        shl  r1, r1, 24
        li   r2, 1
        jal  r7, bytes
word:   li   r0, LEFT
        ld   r2, [r0 + 0]
        beq  r2, 0, crc
        sub  r5, r2, 4
        bge  r5, 0, whole
        li   r5, 0
whole:  st   r5, [r0 + 0]
        sub  r2, r2, r5
        pop  r1
        jal  r7, bytes
        beq  r0, r0, word
crc:    add  r1, r3, 0
        li   r2, 3
        jal  r7, bytes
        shl  r4, r4, 10          ; frame end (0, 1) and idle line
        or   r4, r4, 0x1ff
fill:   shr  r0, r4, 30
        bne  r0, 0, ready
        shl  r4, r4, 10
        or   r4, r4, 0x3ff
        beq  r0, r0, fill
ready:  st   r4, [r6 + 0]
        li   r1, 0
        sync 64clk
        pin  1, 0                ; transmission start
        adv  500ns
        pin  1, 1
        adv  100ns
out:    ld   r2, [r1 + 0]
        add  r1, r1, 1
        sendm r2, 30
        bge  r6, r1, out
        adv  1.1us
        beq  r0, r0, next

; r2 bytes of r1, highest first: into the checksum r3 and to memory at r6. r4 collects three, under a leading 1
bytes:  shr  r0, r1, 24
        shl  r1, r1, 8
        shl  r4, r4, 10
        or   r4, r4, r0
        or   r4, r4, 0x200
        shl  r0, r0, 24
        xor  r3, r3, r0
        li   r0, 8
bit:    shl  r5, r3, 1
        bge  r3, 0, keep
        liw  r3, top(0x5d6dcb, 24)
        xor  r5, r5, r3
keep:   add  r3, r5, 0
        sub  r0, r0, 1
        bne  r0, 0, bit
        shr  r0, r4, 30
        beq  r0, 0, more
        st   r4, [r6 + 0]
        add  r6, r6, 1
        li   r4, 1
more:   sub  r2, r2, 1
        bne  r2, 0, bytes
        jr   r7
