; Writes a word of an EM4305 identity tag. p0 drives the coil of the reader at 125 kHz. A 1 is 32 cycles of field, a 0 is 16 and
; then 16 without. Host words: the address, 0 to 15, then the 32 bits.
.clock 60MHz
.equ CYCLE 8us
.thread 0
        cfg  period, CYCLE / 2
        cfg  data, 0
        liw  r5, 0x55555555
        sync 32clk
        pin  1, 0
next:   pop  r0
        pop  r4
        sync 64clk
        li   r2, 40                       ; power up
        jal  r7, field
        adv  55 * CYCLE                   ; field stop, then a 0, "write word" (0, 1, 0) with parity, the address with parity
        and  r0, r0, 15
        shr  r1, r0, 2
        xor  r1, r1, r0
        shr  r3, r1, 1
        xor  r1, r1, r3
        and  r1, r1, 1
        shl  r1, r1, 11
        shl  r3, r0, 5
        or   r3, r3, r1
        or   r3, r3, 0b10100
        li   r1, 12
        jal  r6, bits
        li   r0, 0                        ; the parity of the columns
data:   and  r3, r4, 0xff                 ; four bytes, each with its parity
        xor  r0, r0, r3
        shr  r1, r3, 4
        xor  r1, r1, r3
        shr  r2, r1, 2
        xor  r1, r1, r2
        shr  r2, r1, 1
        xor  r1, r1, r2
        and  r1, r1, 1
        shl  r1, r1, 8
        or   r3, r3, r1
        li   r1, 9
        jal  r6, bits
        shr  r4, r4, 8
        add  r0, r0, 0x100
        shr  r1, r0, 8
        bne  r1, 4, data
        and  r3, r0, 0xff
        li   r1, 9                        ; and a 0 at the end
        jal  r6, bits
        li   r2, 90                       ; the tag programs itself as long as it has power
        jal  r7, field
        beq  r0, r0, next
bits:   li   r2, 4                        ; r1 bits of r3, the lowest first
        and  r7, r3, 1
        bne  r7, 0, on
        li   r2, 2
on:     jal  r7, field
        and  r7, r3, 1
        bne  r7, 0, more
        adv  16 * CYCLE
more:   shr  r3, r3, 1
        sub  r1, r1, 1
        bne  r1, 0, bits
        jr   r6
field:  send r5, 16                       ; eight cycles, r2 times
        sub  r2, r2, 1
        bne  r2, 0, field
        jr   r7
