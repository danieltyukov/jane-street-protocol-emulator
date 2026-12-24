; EM4100 identity tag, 125 kHz, 64 periods to a bit: p0 the modulation, a 1 falls in the middle of its bit. Host words: customer number (8 bits), then the
; 32-bit serial number. The program adds the header and the parity of rows and columns.
.clock 60MHz
.thread 0
        liw  r1, 512us
        cfg  period, r1
        cfg  data, 0
        cfg  code, 2             ; Manchester, sends a 1 as a rise, so everything goes out inverted
next:   pop  r0
        pop  r1
        li   r2, 10              ; rows
        li   r3, 0               ; column parity
        shl  r0, r0, 24
        sync 64clk
        li   r4, 0
        send r4, 9
row:    bne  r2, 8, same         ; eight rows from the second word
        add  r0, r1, 0
same:   shr  r4, r0, 28
        shl  r0, r0, 4
        xor  r3, r3, r4
        shr  r5, r4, 2           ; row parity
        xor  r5, r5, r4
        shr  r6, r5, 1
        xor  r5, r5, r6
        and  r5, r5, 1
        shl  r4, r4, 1
        or   r4, r4, r5
        xor  r4, r4, 31
        sendm r4, 5
        sub  r2, r2, 1
        bne  r2, 0, row
        shl  r3, r3, 1
        xor  r3, r3, 31
        sendm r3, 5              ; column parity and a stop bit 0
        beq  r0, r0, next
