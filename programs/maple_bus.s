; Maple bus, between a Dreamcast and its controllers, 2 Mbit/s. p0 SDCKA, p1 SDCKB. The two lines take turns as clock and
; data: a falling edge of one means that the other holds a bit.
; Host words: how many words the frame has, then the words, first byte on top: size, sender, receiver, command, then data.
; The checksum is added.
.clock 60MHz
.equ A 1
.equ B 2
.equ Q 250ns
.data 0
frame:  .word 0
.thread 0
        sync 32clk
        pin  A | B, A | B
next:   pop  r6
        li   r3, frame
        add  r6, r6, r3
        li   r5, 0
load:   pop  r0
        st   r0, [r3]
        xor  r5, r5, r0
        add  r3, r3, 1
        bne  r3, r6, load
        shr  r0, r5, 16                   ; one byte left: the exclusive or of all of them
        xor  r5, r5, r0
        shr  r0, r5, 8
        xor  r5, r5, r0
        shl  r5, r5, 24
        sync 64clk
        pin  A, 0                         ; start: four pulses on B while A is low
        li   r2, 4
start:  adv  Q
        pin  B, 0
        adv  Q
        pin  B, B
        sub  r2, r2, 1
        bne  r2, 0, start
        adv  Q
        pin  A, A
        adv  Q
        li   r3, frame
word:   ld   r0, [r3]
        add  r3, r3, 1
        li   r2, 16
        jal  r7, pairs
        bne  r3, r6, word
        add  r0, r5, 0
        li   r2, 4
        jal  r7, pairs
        pin  A | B, A | B                 ; end: two pulses on A while B is low
        adv  Q
        pin  B, 0
        li   r2, 2
stop:   adv  Q
        pin  A, 0
        adv  Q
        pin  A, A
        sub  r2, r2, 1
        bne  r2, 0, stop
        adv  Q
        pin  B, B
        adv  10us
        beq  r0, r0, next
pairs:  shr  r4, r0, 30                   ; two bits: the upper one on B, the lower one on A
        shl  r0, r0, 2
        or   r1, r4, A
        pin  A | B, r1
        adv  Q
        pin  A, 0
        adv  Q
        or   r1, r4, B
        pin  A | B, r1
        adv  Q
        pin  B, 0
        adv  Q
        sub  r2, r2, 1
        bne  r2, 0, pairs
        jr   r7
