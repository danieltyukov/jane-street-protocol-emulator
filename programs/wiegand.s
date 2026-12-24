; Wiegand 26 bit card reader. p0 pulses low for a 0, p1 for a 1.
; Host words: 24 bits, facility code and card number. The program adds even and odd parity.
.clock 60MHz
.thread 0
        sync 32clk
        pin  3, 3
next:   pop  r0
        shr  r1, r0, 12
        jal  r7, parity
        shl  r4, r2, 25
        and  r1, r0, 0xfff
        jal  r7, parity
        xor  r2, r2, 1
        shl  r0, r0, 1
        or   r0, r0, r4
        or   r0, r0, r2
        li   r3, 26
        sync 64clk
bit:    sub  r3, r3, 1
        shr  r1, r0, r3
        and  r1, r1, 1
        add  r1, r1, 1           ; the pin that pulses
        xor  r1, r1, 3
        pin  3, r1
        adv  50us
        pin  3, 3
        adv  1.95ms
        bne  r3, 0, bit
        adv  8ms
        beq  r0, r0, next
parity: shr  r2, r1, 8           ; of the low twelve bits of r1, into r2
        xor  r1, r1, r2
        shr  r2, r1, 4
        xor  r1, r1, r2
        shr  r2, r1, 2
        xor  r1, r1, r2
        shr  r2, r1, 1
        xor  r2, r1, r2
        and  r2, r2, 1
        jr   r7
