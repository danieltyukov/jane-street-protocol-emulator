; Morse code. p0 is high while the key is down. Host words: characters, 0 to 9, A to Z and space.
.clock 60MHz
.equ WPM 20                               ; words a minute
.data 0
; from '0' on, a leading 1, then a 0 for a short and a 1 for a long sign
codes:  .byte 0x3f, 0x2f, 0x27, 0x23, 0x21, 0x20, 0x30, 0x38, 0x3c, 0x3e, 0, 0, 0, 0, 0, 0, 0
        .byte 0x5, 0x18, 0x1a, 0xc, 0x2, 0x12, 0xe, 0x10, 0x4, 0x17
        .byte 0xd, 0x14, 0x7, 0x6, 0xf, 0x16, 0x1d, 0xa, 0x8, 0x3
        .byte 0x9, 0x11, 0xb, 0x19, 0x1b, 0x1c
.thread 0
        liw  r5, 1200ms / WPM             ; the length of a short sign
        sync 32clk
        pin  1, 0
next:   pop  r0
        sync 64clk
        li   r6, 4
        beq  r0, 32, pause                ; seven silent units between words, three have passed
        sub  r0, r0, '0'
        shr  r1, r0, 2
        ld   r1, [r1 + codes]
        and  r2, r0, 3
        shl  r2, r2, 3
        shr  r1, r1, r2
        shl  r1, r1, 24
        li   r3, 7                        ; how many signs
top:    blt  r1, 0, ready
        shl  r1, r1, 1
        sub  r3, r3, 1
        beq  r0, r0, top
ready:  sync 64clk
sign:   shl  r1, r1, 1
        li   r6, 1
        bge  r1, 0, key
        li   r6, 3
key:    pin  1, 1
        jal  r7, units
        pin  1, 0
        li   r6, 1
        jal  r7, units
        sub  r3, r3, 1
        bne  r3, 0, sign
        li   r6, 2                        ; three between letters
pause:  jal  r7, units
        beq  r0, r0, next
units:  adv  r5                           ; r6 units
        wait -64clk
        sub  r6, r6, 1
        bne  r6, 0, units
        jr   r7
