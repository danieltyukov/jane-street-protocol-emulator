; Anybus CompactCom 40, host side of its SPI mode with four wires at 10 MHz: one transfer of a frame in each direction.
; p0 MOSI, p1 MISO, p2 SCLK (mode 0), p3 /SS.
; Host words: the frame from its SPI control byte to the end of the process data, four bytes a word, the first in 31:24. If the
; number of bytes is odd by two, the last word has them on top. The program reads both lengths from the frame and adds the CRC
; and the padding.
; Back, from thread 1: the frame of the module with its CRC, packed like that. Then 1, or 0 if the CRC is wrong: then the host
; sends the frame again with the same toggle bit.
; Everything goes in words of 16 bits. The receiver asks for the next one when it is ready, so both may wait for their host.
.clock 60MHz
.equ BIT 100ns
.equ SCK 4
.equ SS 8
.equ AT 0                         ; words in data memory: when a word of the frame begins
.equ COUNT 1                      ; and how many come from the host
.equ GOOD 0xc704dd7b              ; what a frame with a right CRC leaves behind
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 8 | 2
        liw  r1, top(0x04c11db7, 32)
        cfg  poly, r1
        cfg  feed, 1
        li   r6, 0
        sync 64clk
        pin  SS | SCK, SS
next:   li   r1, -1
        cfg  crc, r1
        pop  r3
        pop  r4
        li   r5, 4                ; the header, and then the lengths of message and process data
        add  r1, r3, 0
        jal  r7, length
        shr  r1, r4, 16
        jal  r7, length
        st   r5, [r6 + COUNT]
        sync 64clk
        pin  SS, 0
        adv  BIT
        jal  r0, pair
        add  r3, r4, 0
        jal  r0, pair
        sub  r5, r5, 4
fields: blt  r5, 2, last
        pop  r3
        jal  r0, pair
        sub  r5, r5, 2
        beq  r6, 0, fields
last:   beq  r5, 0, sum
        pop  r3
        shr  r1, r3, 16
        jal  r7, word
sum:    ld   r3, [r6 + 0x100]
        xor  r3, r3, -1
        jal  r0, pair
        li   r1, 0
        jal  r7, word             ; padding, while the module ends its CRC
        sync 64clk
        pin  SS, SS
        beq  r6, 0, next

length: shr  r2, r1, 8            ; the low byte of a length comes first
        and  r2, r2, 255
        add  r5, r5, r2
        and  r1, r1, 255
        shl  r1, r1, 8
        add  r5, r5, r1
        jr   r7

pair:   shr  r1, r3, 16
        jal  r7, word
        add  r1, r3, 0
        jal  r7, word
        jr   r0

word:   await                     ; the receiver is ready
        sync 64clk
        gett r2
        st   r2, [r6 + AT]
        signal 2
        sendm r1, 16
        jr   r7

.thread 1
        cfg  period, BIT
        cfg  timed, 1 << 4 | 1
        liw  r1, top(0x04c11db7, 32)
        cfg  poly, r1
        cfg  feed, 2
        li   r6, 0
frame:  li   r1, -1
        cfg  crc, r1
        li   r3, 0
        signal 1
        await
        ld   r5, [r6 + COUNT]
        add  r5, r5, 3            ; CRC and padding
take:   ld   r1, [r6 + AT]
        sett r1
        recvm 16
        get  r1
        shl  r4, r4, 16
        or   r4, r4, r1
        sub  r5, r5, 1
        xor  r3, r3, 1
        bne  r3, 0, half
        push r4
half:   beq  r5, 0, end
        signal 1
        await
        beq  r6, 0, take
end:    beq  r3, 0, check
        shl  r4, r4, 16
        push r4
check:  ld   r1, [r6 + 0x100]
        liw  r2, GOOD
        li   r3, 1
        beq  r1, r2, tell
        li   r3, 0
tell:   push r3
        beq  r6, 0, frame
