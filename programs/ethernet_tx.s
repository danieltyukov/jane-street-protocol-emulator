; 10BASE-T transmitter. p0 and p1 are the two sides of the pair. The host writes the frame, without checksum, into
; data memory, padded to whole words, and then sends its length in words.
.clock 60MHz
.thread 0
        cfg  period, 100ns
        cfg  data, 0 | 1 << 4 | 1 << 7
        cfg  code, 2             ; Manchester
        liw  r1, 0x04c11db7
        cfg  poly, r1
        li   r7, 0
        sync 32clk
        pin  3, 0
next:   pop  r2
        li   r1, -1
        cfg  crc, r1
        cfg  feed, 0
        li   r3, 0
        liw  r4, 0x55555555
        liw  r5, 0xd5555555
        sync 64clk
        send r4, 32              ; preamble and start of frame
        send r5, 32
        cfg  feed, 1
word:   ld   r1, [r3]
        add  r3, r3, 1
        send r1, 32
        bne  r3, r2, word
        ld   r1, [r7 + 0x100]
        xor  r1, r1, -1
        sendm r1, 32
        pin  3, 1                ; end of frame: high for three bits, then silence
        adv  300ns
        pin  3, 0
        adv  9.6us
        push r2
        beq  r0, r0, next
