; Writes a T5577 identity tag. p0 drives the coil of the reader at 125 kHz: data are the times between gaps in the carrier.
; Host words: the 32 bits of a block, then its number, with bit 3 set to lock it.
.clock 60MHz
.equ CYCLE 8us
.thread 0
        cfg  period, CYCLE / 2
        cfg  data, 0
        liw  r5, 0x55555555
        sync 32clk
        pin  1, 0
next:   pop  r0
        pop  r1
        shr  r3, r1, 3                    ; 38 bits: 1, 0, lock, the block, its number. The first six in r3
        and  r3, r3, 1
        or   r3, r3, 4
        shl  r3, r3, 3
        shr  r4, r0, 29
        or   r3, r3, r4
        shl  r3, r3, 26
        shl  r0, r0, 3
        and  r1, r1, 7
        or   r0, r0, r1
        sync 64clk
        li   r2, 32                       ; 256 cycles to wake the tag up
        jal  r6, carrier
        adv  30 * CYCLE                   ; start gap
        li   r1, 6
        jal  r7, bits
        add  r3, r0, 0
        li   r1, 32
        jal  r7, bits
        li   r2, 90                       ; the tag programs itself as long as it has power
        jal  r6, carrier
        beq  r0, r0, next
bits:   li   r2, 3                        ; 24 cycles for a 0, 56 for a 1
        bge  r3, 0, write
        li   r2, 7
write:  jal  r6, carrier
        adv  22 * CYCLE                   ; gap
        shl  r3, r3, 1
        sub  r1, r1, 1
        bne  r1, 0, bits
        jr   r7
carrier: send r5, 16                      ; eight cycles, ending low
        sub  r2, r2, 1
        bne  r2, 0, carrier
        jr   r6
