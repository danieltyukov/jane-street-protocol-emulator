; LIN 2.x commander at 19200 baud on p0. The program adds the parity of the identifier and the enhanced checksum.
; Host words: bits 5:0 identifier, 11:8 number of data bytes. Then the data, four bytes to a word, lowest first.
.clock 60MHz
.equ BAUD 19200
.thread 0
        cfg  period, baud(BAUD)
        cfg  data, 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        shr  r4, r0, 8
        and  r1, r0, 0x3f
        shr  r2, r1, 1           ; bit 6: identifier bits 0, 1, 2 and 4 added up
        xor  r2, r2, r1
        shr  r3, r1, 2
        xor  r2, r2, r3
        shr  r3, r1, 4
        xor  r2, r2, r3
        and  r2, r2, 1
        shl  r2, r2, 6
        shr  r3, r1, 1           ; bit 7: the opposite of bits 1, 3, 4 and 5 added up
        shr  r6, r1, 3
        xor  r3, r3, r6
        shr  r6, r1, 4
        xor  r3, r3, r6
        shr  r6, r1, 5
        xor  r3, r3, r6
        xor  r3, r3, 1
        and  r3, r3, 1
        shl  r3, r3, 7
        or   r1, r1, r2
        or   r1, r1, r3          ; also the start of the checksum
        sync 32clk
        pin  1, 0                ; break
        adv  14 * baud(BAUD)
        pin  1, 1
        adv  2 * baud(BAUD)
        li   r0, 0x55
        jal  r7, char
        add  r0, r1, 0
        jal  r7, char
        li   r5, 0
byte:   and  r2, r5, 3
        bne  r2, 0, have
        pop  r6
have:   and  r0, r6, 0xff
        shr  r6, r6, 8
        add  r1, r1, r0          ; sum with the carry added back
        shr  r2, r1, 8
        and  r1, r1, 0xff
        add  r1, r1, r2
        jal  r7, char
        add  r5, r5, 1
        blt  r5, r4, byte
        xor  r0, r1, 0xff
        jal  r7, char
        beq  r0, r0, next
char:   shl  r0, r0, 1
        or   r0, r0, 0x200
        sync 32clk
        send r0, 10
        jr   r7
