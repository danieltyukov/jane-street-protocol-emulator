; Modbus RTU over RS-485. p0 the data, p1 high while the line driver is on. The CRC comes from the bit engine.
; Host words: number of bytes, then the bytes, four to a word, lowest first.
.clock 60MHz
.equ BAUD 115200
.thread 0
        cfg  period, baud(BAUD)
        cfg  data, 0
        liw  r0, top(0x8005, 16)
        cfg  poly, r0
        li   r7, 0
        sync 32clk
        pin  3, 1
next:   pop  r4
        li   r0, -0x10000        ; ffff in the top half
        cfg  crc, r0
        sync 64clk
        pin  2, 2
        adv  baud(BAUD)
        li   r5, 0
byte:   and  r2, r5, 3
        bne  r2, 0, have
        pop  r6
have:   send r7, 1               ; start bit, r7 is 0
        cfg  feed, 1
        send r6, 8
        cfg  feed, 0
        li   r1, 1
        send r1, 1
        shr  r6, r6, 8
        add  r5, r5, 1
        blt  r5, r4, byte
        ld   r6, [r7 + 0x100]
        shr  r6, r6, 24          ; its first bit is the highest
        send r7, 1
        sendm r6, 8
        send r1, 1
        ld   r6, [r7 + 0x100]
        shr  r6, r6, 16
        send r7, 1
        sendm r6, 8
        send r1, 1
        pin  2, 0
        adv  32 * baud(BAUD)     ; silence that ends the frame
        beq  r0, r0, next
