; SD card in its native mode, command line at 400 kHz. p0 CMD (open drain, as during identification), p1 CLK.
; Host words: command number in bits 5:0, length of the answer in 32-bit words in bits 10:8, bit 11 if eight more bits
; follow those words; then the argument. The program adds the CRC-7. To the host: the first eight bits of the answer,
; its words and its last eight bits, or -1 if the card stays silent for 64 clocks.
.clock 60MHz
.thread 0
        cfg  period, baud(400000)
        cfg  data, 0
        cfg  clock, 8 | 1        ; rests low, data is taken at the rise
        cfg  timed, 0
        liw  r7, top(0x09, 7)
        cfg  poly, r7
        li   r6, -1
        li   r7, 0
        sync 32clk
        pin  3, 1
        send r6, 32              ; clocks for the card to wake up
        send r6, 32
        send r6, 16
next:   pop  r0
        pop  r1
        cfg  crc, r7
        and  r2, r0, 0x3f
        or   r2, r2, 0x40        ; start bit 0, then 1: from the host
        sync 64clk
        cfg  feed, 1
        sendm r2, 8
        sendm r1, 32
        cfg  feed, 0
        ld   r2, [r7 + 0x100]
        shr  r2, r2, 24
        or   r2, r2, 1
        sendm r2, 8
        shr  r3, r0, 8
        and  r3, r3, 7
        beq  r3, 0, gap
        li   r4, 64
start:  bothm r6, 1            ; a sent 1 leaves the line to the card
        get  r5
        beq  r5, 0, answer
        sub  r4, r4, 1
        bne  r4, 0, start
        push r6
        beq  r0, r0, gap
answer: bothm r6, 7
        get  r5
        push r5
word:   bothm r6, 32
        get  r5
        push r5
        sub  r3, r3, 1
        bne  r3, 0, word
        and  r4, r0, 0x800
        beq  r4, 0, gap
        bothm r6, 8
        get  r5
        push r5
gap:    sync 64clk
        send r6, 8               ; the card needs eight clocks after everything
        beq  r0, r0, next
