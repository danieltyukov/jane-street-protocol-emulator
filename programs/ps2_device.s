; PS/2 keyboard side: sends each host byte as a frame with odd parity. p0 data, p1 clock, both open drain, 12.5 kHz.
.clock 60MHz
.thread 0
        cfg  period, 80us
        cfg  data, 0
        cfg  clock, 8 | 1 | 1 << 4         ; rests high; data changes while it is high
        sync 32clk
        pin  3, 3
next:   pop  r0
        shr  r1, r0, 4
        xor  r1, r1, r0
        shr  r2, r1, 2
        xor  r1, r1, r2
        shr  r2, r1, 1
        xor  r1, r1, r2
        xor  r1, r1, 1
        and  r1, r1, 1
        shl  r1, r1, 9
        shl  r0, r0, 1
        or   r0, r0, r1
        or   r0, r0, 0x400
        sync 64clk
        send r0, 11
        pin  1, 1
        adv  200us
        beq  r0, r0, next
