; Contactless card reader to card, ISO 14443A at 106 kbit/s. p0 is low for the 2.5 us pauses in the field.
; Host words: a byte in 7:0. Bit 8: the last one of the frame. Bit 9: a short frame, seven bits without parity.
.clock 60MHz
.equ BIT baud(13560000 / 128)
.equ PAUSE 2.5us
.thread 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        sync 64clk
        li   r3, 0                        ; the bit before
        li   r1, 0
        li   r2, 1
        jal  r7, bits                     ; start
byte:   and  r1, r0, 0xff
        li   r2, 7
        and  r4, r0, 0x200
        bne  r4, 0, out
        li   r2, 9
        shr  r4, r1, 4                    ; odd parity
        xor  r4, r4, r1
        shr  r5, r4, 2
        xor  r4, r4, r5
        shr  r5, r4, 1
        xor  r4, r4, r5
        xor  r4, r4, 1
        and  r4, r4, 1
        shl  r4, r4, 8
        or   r1, r1, r4
out:    jal  r7, bits
        and  r4, r0, 0x300
        bne  r4, 0, end
        pop  r0
        beq  r0, r0, byte
end:    li   r1, 0
        li   r2, 1
        jal  r7, bits
        adv  100us
        beq  r0, r0, next
bits:   and  r4, r1, 1                    ; r2 bits of r1
        shr  r1, r1, 1
        beq  r4, 0, zero
        adv  BIT / 2                      ; a 1 pauses in the middle
        pin  1, 0
        adv  PAUSE
        pin  1, 1
        adv  BIT / 2 - PAUSE
        beq  r0, r0, more
zero:   bne  r3, 0, quiet                 ; a 0 at the start, unless it follows a 1
        pin  1, 0
        adv  PAUSE
        pin  1, 1
        adv  BIT - PAUSE
        beq  r0, r0, more
quiet:  adv  BIT
more:   add  r3, r4, 0
        sub  r2, r2, 1
        bne  r2, 0, bits
        jr   r7
